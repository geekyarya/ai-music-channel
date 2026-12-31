"""ffmpeg assembly: one slow zoom/pan shot per beat → horror grade (flicker, grain, vignette, cold tint) →
burned-in Devanagari subtitles (libass) → narration + ambience. Also the thumbnail."""
from __future__ import annotations

import os
import subprocess

from PIL import Image, ImageDraw, ImageEnhance, ImageFilter

FPS = 30
FONT_DIRS = ["/usr/share/fonts/truetype/noto", "/usr/share/fonts/opentype/noto"]


def _run(cmd: list[str]) -> None:
    p = subprocess.run(cmd, capture_output=True, text=True)
    if p.returncode != 0:
        raise RuntimeError(f"ffmpeg failed: {p.stderr[-1500:]}")


def font_path(bold: bool = True, latin: bool = False) -> str:
    name = ("NotoSans" if latin else "NotoSansDevanagari") + ("-Bold.ttf" if bold else "-Regular.ttf")
    for d in FONT_DIRS:
        if os.path.exists(os.path.join(d, name)):
            return os.path.join(d, name)
    raise FileNotFoundError("Noto Sans Devanagari not found (apt install fonts-noto-core)")


def _motion(i: int, frames: int) -> tuple[str, str, str]:
    """zoompan z/x/y expressions; four gentle moves in rotation."""
    k = i % 4
    zin = f"1.0+0.12*on/{frames}"
    zout = f"1.12-0.12*on/{frames}"
    cx, cy = "iw/2-(iw/zoom/2)", "ih/2-(ih/zoom/2)"
    if k == 0:
        return zin, cx, cy
    if k == 1:
        return "1.10", f"(iw-iw/zoom)*on/{frames}", cy           # pan left → right
    if k == 2:
        return zout, cx, cy
    return "1.10", f"(iw-iw/zoom)*(1-on/{frames})", cy           # pan right → left


def segment(img: str, i: int, dur: float, W: int, H: int, out: str, fps: int = FPS, fast: bool = False) -> str:
    frames = max(2, round(dur * fps))
    z, x, y = _motion(i, frames)
    fade = min(0.35, dur / 4)
    k = 1.5 if fast else 2  # fast: lighter zoom canvas (≈2× quicker, for 20-55 min videos)
    sw, sh = int(W * k) // 2 * 2, int(H * k) // 2 * 2
    vf = (f"scale={sw}:{sh}:force_original_aspect_ratio=increase:flags=lanczos,crop={sw}:{sh},"
          f"zoompan=z='{z}':x='{x}':y='{y}':d={frames}:s={W}x{H}:fps={fps},"
          f"fade=t=in:st=0:d={fade:.2f},fade=t=out:st={max(0, dur - fade):.2f}:d={fade:.2f},setsar=1,format=yuv420p")
    _run(["ffmpeg", "-y", "-loglevel", "error", "-loop", "1", "-i", img, "-vf", vf, "-frames:v", str(frames),
          "-r", str(fps), "-c:v", "libx264", "-preset", "ultrafast" if fast else "veryfast", "-crf", "16", "-an",
          out])
    return out


def assemble(images: list[str], starts: list[float], total: float, overlay: str, audio: str, out: str,
             W: int, H: int, tmp: str, crf: int = 19, fps: int = FPS, fast: bool = False,
             calm: bool = False) -> str:
    """images[i] is shown from starts[i] until starts[i+1] (the first from 0).
    fast → lighter settings for 20-55 minute videos; calm → no flicker (Sleep Specials)."""
    edges = [0.0] + list(starts[1:]) + [total]
    segs = []
    for i, img in enumerate(images):
        segs.append(segment(img, i, edges[i + 1] - edges[i], W, H, os.path.join(tmp, f"seg_{i:03d}.mp4"), fps,
                            fast))
        if i % 10 == 0:
            print(f"   rendered shot {i + 1}/{len(images)}")
    lst = os.path.join(tmp, "segs.txt")
    with open(lst, "w") as fh:
        fh.writelines(f"file '{os.path.abspath(s)}'\n" for s in segs)
    # pad to a multiple of 64 px while grading: some ffmpeg builds smear colour into the last columns of
    # widths like 1080 (seen as an orange stripe on the right edge); the pad is cropped off again
    flicker = "0" if calm else "-0.06*lt(mod(t*1.3+3*sin(t*0.29),4.7),0.06)+0.012*sin(t*29)"
    grade = ("pad=ceil(iw/64)*64:ih:0:0,eq=eval=frame:saturation=0.72:contrast=1.10:gamma=0.94:"
             f"brightness='{flicker}',"
             "colorbalance=rs=-0.03:bs=0.06:rm=-0.02:bm=0.03:rh=0.02:bh=-0.02,"
             f"noise=alls=13:allf=t+u,vignette=angle=PI/3.6,crop={W}:{H}:0:0")
    _run(["ffmpeg", "-y", "-loglevel", "error", "-f", "concat", "-safe", "0", "-i", lst, "-f", "concat", "-safe", "0",
          "-i", overlay, "-i", audio,
          "-filter_complex", f"[0:v]{grade}[g];[1:v]format=rgba,fps={fps}[s];[g][s]overlay=0:0:eof_action=repeat,"
          "format=yuv420p[v]", "-map", "[v]", "-map", "2:a",
          "-c:v", "libx264", "-preset", "veryfast" if fast else "medium", "-crf", str(crf), "-profile:v", "high",
          "-r", str(fps), "-g", str(fps * 2), "-c:a", "aac", "-b:a", "192k", "-ar", "48000", "-shortest",
          "-movflags", "+faststart", out])
    return out


# ─── thumbnail ────────────────────────────────────────────────────────────────
def thumbnail(img: str, text: str, out: str, badge: str = "", W: int = 1280, H: int = 720) -> str:
    """Dark frame + big Hindi text (yellow/white with a heavy black outline) + optional red badge."""
    import subs
    im = Image.open(img).convert("RGB")
    s = max(W / im.width, H / im.height)
    im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    im = im.crop(((im.width - W) // 2, (im.height - H) // 2, (im.width - W) // 2 + W, (im.height - H) // 2 + H))
    im = ImageEnhance.Contrast(ImageEnhance.Brightness(im).enhance(0.8)).enhance(1.25)
    shade = Image.new("L", (W, H), 0)
    ImageDraw.Draw(shade).rectangle([0, int(H * 0.45), W, H], fill=200)
    im = Image.composite(Image.new("RGB", (W, H), (0, 0, 0)), im, shade.filter(ImageFilter.GaussianBlur(90)))
    d = ImageDraw.Draw(im)
    words = text.split()
    lines = [" ".join(words[: (len(words) + 1) // 2]), " ".join(words[(len(words) + 1) // 2:])] \
        if len(text) > 12 and len(words) > 1 else [text]
    y = H - 50
    for k, ln in enumerate(reversed(lines)):
        size = 200 if len(lines) == 1 else 150
        while size > 50 and subs.text_width(d, ln, size) > W - 100:
            size -= 6
        y -= int(size * 1.25)
        fill = (255, 214, 0) if k == len(lines) - 1 else (255, 255, 255)
        subs.draw_text(d, (W - subs.text_width(d, ln, size)) / 2, y, ln, size, fill=fill, stroke_width=12,
                       stroke_fill=(0, 0, 0))
    if badge:
        bw = subs.text_width(d, badge, 64) + 60
        d.rounded_rectangle([30, 30, 30 + bw, 130], radius=18, fill=(200, 16, 16))
        subs.draw_text(d, 60, 36, badge, 64, fill=(255, 255, 255))
    im.save(out, quality=92)
    return out


def _face_box(im: Image.Image):
    """Largest face (x, y, w, h) in the picture, or None (OpenCV Haar cascades; no download needed)."""
    try:
        import cv2
        import numpy as np
        k = 640 / im.width
        g = cv2.equalizeHist(cv2.cvtColor(np.asarray(im.convert("RGB").resize((640, round(im.height * k)))),
                                          cv2.COLOR_RGB2GRAY))
        found = []
        for casc in ("haarcascade_frontalface_default.xml", "haarcascade_frontalface_alt2.xml",
                     "haarcascade_profileface.xml"):
            cc = cv2.CascadeClassifier(cv2.data.haarcascades + casc)
            for img, flip in ((g, False), (cv2.flip(g, 1), True)):
                for x, y, w, h in cc.detectMultiScale(img, 1.08, 4, minSize=(40, 40)):
                    found.append(((640 - x - w) if flip else x, y, w, h))
            if found:
                break
        if not found:
            return None
        x, y, w, h = max(found, key=lambda r: r[2] * r[3])
        return tuple(int(v / k) for v in (x, y, w, h))
    except Exception:  # noqa: BLE001
        return None


def _calm_right(im: Image.Image) -> bool:
    """True if the right half is less busy (better for text) than the left half."""
    import numpy as np
    g = np.asarray(im.convert("L").resize((320, 180)), np.float32)
    e = np.abs(np.diff(g, axis=1))
    return e[:, 160:].mean() < e[:, :160].mean()


def _cover(im: Image.Image, W: int, H: int) -> Image.Image:
    s = max(W / im.width, H / im.height)
    im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    return im.crop(((im.width - W) // 2, (im.height - H) // 2, (im.width - W) // 2 + W, (im.height - H) // 2 + H))


def pick_thumb(candidates: list[str], W: int = 1280, H: int = 720) -> str:
    """Best picture for the cover: a clear, large face wins (faces are the trait most tied to breakout
    thumbnails), then contrast and sharpness."""
    import numpy as np
    best, score = candidates[0], -1.0
    for c in candidates:
        try:
            im = _cover(Image.open(c).convert("RGB"), W, H)
        except Exception:  # noqa: BLE001
            continue
        g = np.asarray(im.convert("L"), np.float32)
        sharp = float(np.abs(np.diff(g, axis=1)).mean())
        f = _face_box(im)
        sc = g.std() / 64 + sharp / 12 + (3.0 + 6.0 * f[2] * f[3] / (W * H) if f else 0.0)
        if sc > score:
            best, score = c, sc
    return best


def _grade(im: Image.Image, face) -> Image.Image:
    """Punchy but natural: stretch levels, more colour, light on the face, edges never pure black
    (a black-edged thumbnail melts into YouTube's dark mode)."""
    import numpy as np
    a = np.asarray(im, np.float32)
    lo, hi = np.percentile(a, 1), np.percentile(a, 99.5)
    a = np.clip((a - lo) * 255 / max(1, hi - lo), 0, 255)
    im = Image.fromarray(a.astype("uint8"))
    im = ImageEnhance.Color(im).enhance(1.3)
    im = ImageEnhance.Contrast(im).enhance(1.12)
    W, H = im.size
    if face:
        x, y, w, h = face
        light = Image.new("L", (W, H), 0)
        ImageDraw.Draw(light).ellipse([x - w, y - h, x + 2 * w, y + 2 * h], fill=70)
        light = light.filter(ImageFilter.GaussianBlur(w // 1.5 + 1))
        im = Image.composite(ImageEnhance.Brightness(im).enhance(1.35), im, light)
    a = np.asarray(im, np.float32)
    return Image.fromarray(np.clip(a * 0.9 + 18, 0, 255).astype("uint8"))  # lift the blacks a little


def _shadow_text(im, d, x, y, text, size, fill, stroke=12):
    import subs
    sh = Image.new("L", im.size, 0)
    subs.draw_text(ImageDraw.Draw(sh), x + 8, y + 10, text, size, fill=200, stroke_width=stroke, stroke_fill=200)
    im.paste((0, 0, 0), (0, 0), sh.filter(ImageFilter.GaussianBlur(9)))
    subs.draw_text(ImageDraw.Draw(im), x, y, text, size, fill=fill, stroke_width=stroke, stroke_fill=(0, 0, 0))


def thumbnail_doc(img, words: str, label: str, out: str, big: str = "", W: int = 1280, H: int = 720) -> str:
    """Click-worthy cover, built from what breakout thumbnails share: one clear focal point (a lit face if
    there is one), 3-5 huge words placed on the side AWAY from the face (never covering it), heavy outline +
    drop shadow, one keyword in yellow, a red label, bright enough to stand out in dark mode.
    img = one path or a list of candidates (the best is picked). big = series name (shown in red above the
    words). If assets/face/*.png exists (a cut-out photo), it is placed on the side away from the text."""
    import glob
    import subs
    cands = img if isinstance(img, list) else [img]
    im = _cover(Image.open(pick_thumb(cands, W, H)).convert("RGB"), W, H)
    face = _face_box(im)
    im = _grade(im, face)
    own = sorted(glob.glob(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                        "assets", "face", "*.png")))
    text_right = face[0] + face[2] / 2 < W / 2 if face else _calm_right(im)
    if own:  # the creator's own face on the left, text on the right
        f = Image.open(own[hash(out) % len(own)]).convert("RGBA")
        f = f.resize((int(f.width * H * 0.98 / f.height), int(H * 0.98)), Image.LANCZOS)
        im.paste(f, (-int(f.width * 0.08), H - f.height), f)
        text_right = True
    # darken only behind the text, so the face and the scene stay bright
    zone = Image.new("L", (W, H), 0)
    if text_right:
        ImageDraw.Draw(zone).rectangle([int(W * 0.5), 0, W, H], fill=150)
    else:
        ImageDraw.Draw(zone).rectangle([0, 0, int(W * 0.5), H], fill=150)
    im = Image.composite(Image.new("RGB", (W, H), (0, 0, 0)), im, zone.filter(ImageFilter.GaussianBlur(120)))
    d = ImageDraw.Draw(im)
    x0, x1 = (int(W * 0.48), W - 36) if text_right else (36, int(W * 0.52))
    maxw = x1 - x0
    ws = [w for w in (words or "").upper().split() if w][:4 if not big else 3]
    lines = [" ".join(ws[: (len(ws) + 1) // 2]), " ".join(ws[(len(ws) + 1) // 2:])] if len(ws) > 2 else [" ".join(ws)]
    lines = [ln for ln in lines if ln]
    rows = ([(big, (235, 25, 25))] if big else []) + [
        (ln, (255, 222, 0) if k == len(lines) - 1 else (255, 255, 255)) for k, ln in enumerate(lines)]
    sizes = []
    for k, (txt, _) in enumerate(rows):
        size = 170 if (face or own) else 150
        if big and k == 0:
            size = int(size * 0.8)
        while size > 96 and subs.text_width(d, txt, size) > maxw:  # ≥96 px stays readable on a phone
            size -= 4
        sizes.append(size)
    block = sum(int(sz * 1.08) for sz in sizes)
    y = (H - block) // 2 + 40
    for (txt, col), sz in zip(rows, sizes):
        tw = subs.text_width(d, txt, sz)
        x = x0 + (maxw - tw) / 2
        _shadow_text(im, d, x, y, txt, sz, col)
        y += int(sz * 1.08)
    if label:
        d = ImageDraw.Draw(im)
        lw = subs.text_width(d, label, 38) + 44
        lx = W - 36 - lw if text_right else 36
        d.rounded_rectangle([lx, 30, lx + lw, 92], radius=14, fill=(214, 18, 18))
        subs.draw_text(d, lx + 22, 36, label, 38, fill=(255, 255, 255))
    im.save(out, quality=93)
    return out


ANTON = os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))), "assets", "fonts",
                     "Anton-Regular.ttf")
if not os.path.exists(ANTON):  # never fail a finished video over the cover font
    ANTON = font_path(bold=True, latin=True)


def thumbnail_rkk(img, words: str, side: str, out: str, W: int = 1280, H: int = 720) -> str:
    """Cover in the style of the animated Hindi horror channel we follow: a full illustrated scene (frightened
    character + the entity), 2-3 big Hinglish words in cream condensed capitals at the top-left (red when the
    words trail off with "..."), optional small words top-right (e.g. RAAT 2:40 BAJE). Text avoids the face."""
    from PIL import ImageFont
    cands = img if isinstance(img, list) else [img]
    im = _cover(Image.open(pick_thumb(cands, W, H)).convert("RGB"), W, H)
    face = _face_box(im)
    im = ImageEnhance.Contrast(ImageEnhance.Color(im).enhance(1.15)).enhance(1.08)
    top = Image.new("L", (W, H), 0)  # soft dark band at the top so the words always read
    ImageDraw.Draw(top).rectangle([0, 0, W, int(H * 0.30)], fill=150)
    im = Image.composite(Image.new("RGB", (W, H), (5, 8, 18)), im, top.filter(ImageFilter.GaussianBlur(60)))
    cream, red = (245, 230, 198), (232, 40, 36)
    words, side = (words or "").upper().strip(), (side or "").upper().strip()
    # main words go on the side away from a face near the top
    left = not (face and face[0] + face[2] / 2 < W * 0.45 and face[1] < H * 0.45)

    def fit(text, maxw, size):
        while size > 40:
            f = ImageFont.truetype(ANTON, size)
            if ImageDraw.Draw(im).textlength(text, font=f) <= maxw:
                return f
            size -= 4
        return ImageFont.truetype(ANTON, 40)

    def put(text, f, x, y, fill):
        sh = Image.new("L", (W, H), 0)
        ImageDraw.Draw(sh).text((x + 5, y + 7), text, font=f, fill=230)
        im.paste((0, 0, 0), (0, 0), sh.filter(ImageFilter.GaussianBlur(7)))
        ImageDraw.Draw(im).text((x, y), text, font=f, fill=fill, stroke_width=3, stroke_fill=(10, 10, 14))

    d = ImageDraw.Draw(im)
    main_w = W * (0.55 if side else 0.9)
    lines = [words]
    if words and ImageDraw.Draw(im).textlength(words, font=ImageFont.truetype(ANTON, 118)) > main_w and " " in words:
        ws = words.split()
        lines = [" ".join(ws[: (len(ws) + 1) // 2]), " ".join(ws[(len(ws) + 1) // 2:])]
    col = red if words.endswith("...") or words.endswith("…") else cream
    y = 26
    for ln in [x for x in lines if x]:
        f = fit(ln, main_w, 132)
        tw = d.textlength(ln, font=f)
        put(ln, f, 36 if left else W - 36 - tw, y, col)
        y += int(f.size * 1.08)
    if side:
        sl = side.split()
        rows = [side] if len(side) <= 12 or len(sl) < 2 else [" ".join(sl[: (len(sl) + 1) // 2]),
                                                               " ".join(sl[(len(sl) + 1) // 2:])]
        y = 34
        for r in rows:
            f = fit(r, W * 0.32, 74)
            tw = d.textlength(r, font=f)
            put(r, f, W - 36 - tw if left else 36, y, cream)
            y += int(f.size * 1.05)
    im.save(out, quality=93)
    return out
