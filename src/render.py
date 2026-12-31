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


def thumbnail_doc(img: str, words: str, label: str, out: str, big: str = "", W: int = 1280, H: int = 720) -> str:
    """Documentary-style cover (like the big mystery channels): a cinematic picture, 2-4 huge English words in
    white with the last word in red, a small red label at the top; big = optional entity name (series logo).
    If assets/face/*.png exists (a cut-out photo with a transparent background), it is placed on the left."""
    import glob
    import subs
    im = Image.open(img).convert("RGB")
    s = max(W / im.width, H / im.height)
    im = im.resize((round(im.width * s), round(im.height * s)), Image.LANCZOS)
    im = im.crop(((im.width - W) // 2, (im.height - H) // 2, (im.width - W) // 2 + W, (im.height - H) // 2 + H))
    im = ImageEnhance.Color(ImageEnhance.Contrast(im).enhance(1.25)).enhance(1.15)
    shade = Image.new("L", (W, H), 0)
    ImageDraw.Draw(shade).rectangle([0, int(H * 0.55), W, H], fill=215)
    im = Image.composite(Image.new("RGB", (W, H), (0, 0, 0)), im, shade.filter(ImageFilter.GaussianBlur(70)))
    faces = sorted(glob.glob(os.path.join(os.path.dirname(os.path.dirname(os.path.abspath(__file__))),
                                          "assets", "face", "*.png")))
    x0 = 40
    if faces:
        f = Image.open(faces[hash(img) % len(faces)]).convert("RGBA")
        f = f.resize((int(f.width * H * 0.95 / f.height), int(H * 0.95)), Image.LANCZOS)
        im.paste(f, (0, H - f.height), f)
        x0 = int(f.width * 0.8)
    d = ImageDraw.Draw(im)
    if label:
        lw = subs.text_width(d, label, 40) + 44
        d.rectangle([x0, 34, x0 + lw, 98], fill=(210, 20, 20))
        subs.draw_text(d, x0 + 22, 40, label, 40, fill=(255, 255, 255))
    maxw = W - x0 - 40
    words = (words or "").split()
    lines = [" ".join(words[: (len(words) + 1) // 2]), " ".join(words[(len(words) + 1) // 2:])] \
        if len(words) > 2 else [" ".join(words)]
    lines = [ln for ln in lines if ln]
    y = H - 40
    for k, ln in enumerate(reversed(lines)):
        size = 124
        while size > 50 and subs.text_width(d, ln, size) > maxw:
            size -= 6
        y -= int(size * 1.12)
        last_line = k == 0
        if last_line and " " in ln:  # last word red, the rest white
            head, tail = ln.rsplit(" ", 1)
            subs.draw_text(d, x0, y, head + " ", size, fill=(255, 255, 255), stroke_width=10, stroke_fill=(0, 0, 0))
            subs.draw_text(d, x0 + subs.text_width(d, head + " ", size), y, tail, size, fill=(235, 25, 25),
                           stroke_width=10, stroke_fill=(0, 0, 0))
        else:
            subs.draw_text(d, x0, y, ln, size, fill=(235, 25, 25) if last_line else (255, 255, 255),
                           stroke_width=10, stroke_fill=(0, 0, 0))
    if big:  # series logo (entity name) top-right
        size = 120
        while size > 50 and subs.text_width(d, big, size) > W * 0.55:
            size -= 6
        subs.draw_text(d, W - 40 - subs.text_width(d, big, size), 110, big, size, fill=(235, 25, 25),
                       stroke_width=10, stroke_fill=(0, 0, 0))
    im.save(out, quality=92)
    return out
