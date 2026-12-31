"""One picture per beat. Free backends, tried in order (config images.backends):
kaggle (SDXL on the free Kaggle GPU) → hf_space (FLUX.1-schnell on a free Hugging Face Space) → procedural."""
from __future__ import annotations

import os
import random
import re
import shutil

import numpy as np
from PIL import Image, ImageDraw, ImageFilter

import kaggle_run  # noqa: F401  (imported lazily by callers too)

HERE = os.path.dirname(os.path.abspath(__file__))


def prompts(spec: dict, cfg: dict) -> list[dict]:
    """SDXL reads 77 tokens per text encoder: the shot goes to one, the characters + style to the other."""
    style = " ".join(cfg["images"]["style"].split())
    out = []
    for b in spec["beats"]:
        v = b["visual"]
        chars = [f"{c['name']}: {c.get('look', '')}" for c in spec.get("characters", [])
                 if c["name"].split()[0].lower() in v.lower()]
        out.append({"p1": f"{v}, {style}", "p2": ", ".join(chars + [style]), "full": ", ".join([v] + chars + [style]),
                    "seed": random.randint(1, 2 ** 31 - 1)})
    return out


def _fit(src: str, dst: str, size: tuple[int, int]) -> str:
    im = Image.open(src).convert("RGB")
    W, H = size
    s = max(W / im.width, H / im.height)
    im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    l, t = (im.width - W) // 2, (im.height - H) // 2
    im.crop((l, t, l + W, t + H)).save(dst, quality=94)
    return dst


THUMB_STYLE = ("2D digital illustration, animated horror cartoon style, bold clean outlines, expressive frightened "
               "face clearly lit, dramatic contrast, deep blue night with warm lamp glow, vivid colours, sharp, highly "
               "detailed, thumbnail composition, no text")


def thumb_prompts(spec: dict, n: int = 2) -> list[dict]:
    scene = spec.get("thumb_scene") or (spec["beats"][len(spec["beats"]) // 3]["visual"] if spec.get("beats") else "")
    if not scene:
        return []
    chars = ", ".join(f"{c['name']}: {c.get('look', '')}" for c in spec.get("characters", [])
                      if c["name"].split()[0].lower() in scene.lower())
    return [{"p1": f"{scene}, {THUMB_STYLE}", "p2": ", ".join(filter(None, [chars, THUMB_STYLE])),
             "seed": random.randint(1, 2 ** 31 - 1)} for _ in range(n)]


def _kaggle(ps, cfg, out, size, kind, voice_lines=None, wait=None, thumbs=None) -> list[str | None]:
    if not kaggle_run.have_credentials():
        raise RuntimeError("no Kaggle credentials")
    im = cfg["images"]
    slug = im["kaggle_slug_long"] if kind == "long" else im["kaggle_slug_short"]
    wait = wait or (im["kaggle_wait_minutes_long"] if kind == "long" else im["kaggle_wait_minutes_short"])
    src = os.path.join(out, "kaggle")
    params = {"prompts": [{k: p[k] for k in ("p1", "p2", "seed")} for p in ps],
              "negative": " ".join(im["negative"].split()), "size": list(size), "steps": im.get("steps", 28)}
    datasets = []
    if thumbs:
        params["thumbs"] = thumbs
    if voice_lines:
        params["voice"] = {"lines": voice_lines, "batch": 12}
        datasets = [f"{os.environ.get('KAGGLE_USERNAME', '').strip()}/{im.get('voice_dataset', 'indic-parler-tts-ngr')}"]
    kaggle_run.run(os.path.join(HERE, "sdxl_kernel.py"), params, slug, src, timeout_minutes=wait,
                   requeue_after_minutes=min(30, wait / 2), max_requeues=1, datasets=datasets)
    return [os.path.join(src, f"img_{i:03d}.png") if os.path.exists(os.path.join(src, f"img_{i:03d}.png"))
            else None for i in range(len(ps))]


def gpu_prefetch(spec: dict, cfg: dict, out: str, size: tuple[int, int], voice_lines: list[dict],
                 wait: float) -> dict:
    """One Kaggle GPU session voices every line AND draws every picture (long videos).
    Returns {"prompts", "images": [path|None per beat], "voice": {line index: wav path}}; empty on failure."""
    ps = prompts(spec, cfg)
    try:
        got = _kaggle(ps, cfg, out, size, "long", voice_lines=voice_lines, wait=wait, thumbs=thumb_prompts(spec))
    except Exception as e:  # noqa: BLE001
        print(f"   ! Kaggle GPU session failed: {type(e).__name__}: {str(e)[:300]}")
        return {"prompts": ps, "images": [None] * len(ps), "voice": {}, "thumbs": []}
    src = os.path.join(out, "kaggle")
    thumbs = sorted(os.path.join(src, f) for f in os.listdir(src) if f.startswith("thumb_") and f.endswith(".png"))
    vj = os.path.join(src, "voice.json")
    voice = {}
    if os.path.exists(vj):
        import json
        voice = {int(i): os.path.join(src, f) for i, f in json.load(open(vj))["files"].items()
                 if os.path.exists(os.path.join(src, f))}
    print(f"   Kaggle GPU: {len(voice)}/{len(voice_lines)} voice lines, {sum(1 for g in got if g)}/{len(ps)} pictures")
    return {"prompts": ps, "images": got, "voice": voice, "thumbs": thumbs}


def _hf_space(ps, cfg, out, size, kind, todo) -> list[str | None]:
    from gradio_client import Client
    token = os.environ.get("HF_TOKEN") or None
    res = [None] * len(ps)
    W, H = (size[0] // 16) * 16, (size[1] // 16) * 16
    for space in cfg["images"].get("hf_spaces", []):
        try:
            c = Client(space, token=token, verbose=False)
        except Exception as e:  # noqa: BLE001
            print(f"   ! {space}: {type(e).__name__}: {str(e)[:200]}")
            continue
        fails = 0
        for i in todo:
            if res[i]:
                continue
            try:
                r = c.predict(prompt=ps[i]["full"][:900], seed=ps[i]["seed"] % 2147483647, randomize_seed=False,
                              width=W, height=H, num_inference_steps=4, api_name="/infer")
                path = r[0] if isinstance(r, (list, tuple)) else r
                res[i] = path if isinstance(path, str) and os.path.exists(path) else None
            except Exception as e:  # noqa: BLE001
                fails += 1
                print(f"   ! {space} image {i}: {type(e).__name__}: {str(e)[:160]}")
                if fails >= 3 or re.search(r"quota|exceeded|ZeroGPU", str(e), re.I):
                    break
    return res


def procedural(prompt: str, size: tuple[int, int], seed: int, path: str) -> str:
    """Last-resort art: moonlit fog, a horizon of trees/houses, a lone figure. Dark and moody, never blank."""
    rng = np.random.default_rng(seed)
    W, H = size
    w, h = W // 2, H // 2
    y = np.linspace(0, 1, h)[:, None]
    sky = np.stack([0.03 + 0.10 * (1 - y), 0.05 + 0.14 * (1 - y), 0.07 + 0.18 * (1 - y)], -1) * np.ones((h, w, 1))
    img = Image.fromarray((np.clip(sky, 0, 1) * 255).astype(np.uint8))
    d = ImageDraw.Draw(img)
    mx, my, mr = rng.uniform(0.2, 0.8) * w, rng.uniform(0.12, 0.3) * h, min(w, h) * rng.uniform(0.05, 0.09)
    glow = Image.new("L", (w, h), 0)
    ImageDraw.Draw(glow).ellipse([mx - mr * 3, my - mr * 3, mx + mr * 3, my + mr * 3], fill=90)
    img = Image.composite(Image.new("RGB", (w, h), (150, 170, 180)), img, glow.filter(ImageFilter.GaussianBlur(mr * 2)))
    d = ImageDraw.Draw(img)
    d.ellipse([mx - mr, my - mr, mx + mr, my + mr], fill=(215, 220, 205))
    base = h * rng.uniform(0.62, 0.75)
    p = prompt.lower()
    sil = (8, 10, 14)
    if re.search(r"house|haveli|fort|palace|building|hostel|temple|mill|station", p):
        x = rng.uniform(0.15, 0.45) * w
        bw, bh = w * rng.uniform(0.3, 0.45), h * rng.uniform(0.2, 0.3)
        d.rectangle([x, base - bh, x + bw, base], fill=sil)
        d.polygon([(x - 10, base - bh), (x + bw / 2, base - bh - h * 0.1), (x + bw + 10, base - bh)], fill=sil)
        for k in range(int(rng.integers(1, 4))):
            wx = x + bw * rng.uniform(0.1, 0.8)
            wy = base - bh * rng.uniform(0.35, 0.8)
            d.rectangle([wx, wy, wx + bw * 0.06, wy + bh * 0.12], fill=(200, 150, 60) if k == 0 else (25, 30, 35))
    for k in range(int(rng.integers(6, 14))):  # trees
        tx, th = rng.uniform(0, w), h * rng.uniform(0.15, 0.4)
        d.polygon([(tx - th * 0.18, base), (tx, base - th), (tx + th * 0.18, base)], fill=sil)
    d.rectangle([0, base, w, h], fill=(6, 7, 10))
    if re.search(r"woman|man|girl|boy|figure|ghost|shadow|person|she|he", p):
        fx, fh = rng.uniform(0.55, 0.8) * w, h * 0.18
        d.ellipse([fx - fh * 0.07, base - fh, fx + fh * 0.07, base - fh * 0.85], fill=(4, 4, 6))
        d.polygon([(fx - fh * 0.13, base), (fx, base - fh * 0.88), (fx + fh * 0.13, base)], fill=(4, 4, 6))
    fog = rng.random((h // 8, w // 8))
    fog = np.array(Image.fromarray((fog * 255).astype(np.uint8)).resize((w, h), Image.BICUBIC)
                   .filter(ImageFilter.GaussianBlur(25))) / 255.0
    fog *= np.clip((y - 0.45) * 2.2, 0, 1)
    a = np.asarray(img).astype(np.float32) / 255
    a = a * (1 - fog[..., None] * 0.5) + np.array([0.45, 0.5, 0.55]) * fog[..., None] * 0.5
    Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8)).resize((W, H), Image.LANCZOS).save(path, quality=92)
    return path


def make(spec: dict, cfg: dict, out: str, size: tuple[int, int], kind: str, backends=None,
         prefetched: dict | None = None) -> dict:
    """Returns {"paths": [one jpg per beat], "used": {backend: count}}."""
    os.makedirs(out, exist_ok=True)
    ps = prefetched["prompts"] if prefetched else prompts(spec, cfg)
    final = [os.path.join(out, f"beat_{i:03d}.jpg") for i in range(len(ps))]
    have = [None] * len(ps)
    used = {}
    if prefetched:  # pictures already drawn in the long video's Kaggle GPU session
        for i, g in enumerate(prefetched["images"]):
            if g:
                have[i] = _fit(g, final[i], size)
                used["kaggle"] = used.get("kaggle", 0) + 1
        backends = [b for b in (backends or cfg["images"]["backends"]) if b != "kaggle"]
    for b in backends or cfg["images"]["backends"]:
        todo = [i for i, x in enumerate(have) if not x]
        if not todo:
            break
        print(f"   images: {len(todo)} via {b}…")
        try:
            if b == "kaggle":
                got = _kaggle(ps, cfg, out, size, kind)
            elif b == "hf_space":
                got = _hf_space(ps, cfg, out, size, kind, todo)
            elif b == "procedural":
                got = [procedural(ps[i]["full"], size, ps[i]["seed"], final[i]) if i in todo else None
                       for i in range(len(ps))]
            else:
                continue
        except Exception as e:  # noqa: BLE001
            print(f"   ! {b} failed: {type(e).__name__}: {str(e)[:300]}")
            continue
        for i in todo:
            if got[i]:
                have[i] = _fit(got[i], final[i], size) if got[i] != final[i] else final[i]
                used[b] = used.get(b, 0) + 1
    for i, x in enumerate(have):  # should never happen, but never leave a hole
        if not x:
            have[i] = procedural(ps[i]["full"], size, ps[i]["seed"], final[i])
            used["procedural"] = used.get("procedural", 0) + 1
    print(f"   images done: {used}")
    return {"paths": have, "used": used, "prompts": ps}


def copy_into(paths: list[str], dst_dir: str) -> None:
    os.makedirs(dst_dir, exist_ok=True)
    for p in paths:
        shutil.copy(p, dst_dir)
