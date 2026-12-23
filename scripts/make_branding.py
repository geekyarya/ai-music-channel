"""Generate channel art for the Hindi horror channel.

    python scripts/make_branding.py        → branding/avatar.png, branding/banner.png

Needs fonts-noto-core (Noto Sans Devanagari) and Pillow with raqm. Re-run after changing channel.name /
channel.tagline in config.yaml.
"""
import os
import sys

import numpy as np
import yaml
from PIL import Image, ImageDraw, ImageFilter

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
sys.path.insert(0, os.path.join(ROOT, "src"))
import subs  # noqa: E402
import visuals  # noqa: E402


def grade(img: Image.Image, seed: int) -> Image.Image:
    """Cold tint + film grain + vignette, like the videos."""
    a = np.asarray(img).astype(np.float32) / 255
    a = a * np.array([0.85, 0.95, 1.08])
    rng = np.random.default_rng(seed)
    a += rng.normal(0, 0.035, a.shape[:2])[..., None]
    h, w = a.shape[:2]
    y, x = np.mgrid[0:h, 0:w]
    r = np.sqrt(((x - w / 2) / (w / 2)) ** 2 + ((y - h / 2) / (h / 2)) ** 2)
    a *= np.clip(1.15 - 0.55 * r ** 2, 0.15, 1)[..., None]
    return Image.fromarray((np.clip(a, 0, 1) * 255).astype(np.uint8))


def centered(d, cx, y, text, size, fill, stroke=8):
    subs.draw_text(d, cx - subs.text_width(d, text, size) / 2, y, text, size, fill=fill, stroke_width=stroke,
                   stroke_fill=(0, 0, 0))


def main():
    cfg = yaml.safe_load(open(os.path.join(ROOT, "config.yaml")))
    name, tagline = cfg["channel"]["name"], cfg["channel"].get("tagline", "")
    out = os.path.join(ROOT, "branding")
    os.makedirs(out, exist_ok=True)
    tmp = os.path.join(out, "_bg.png")

    # avatar 800x800 — YouTube/Instagram crop it to a circle: a big red "भूत" over a moonlit haunted house
    visuals.procedural("haunted house at night, a lone ghost figure", (800, 800), 7, tmp)
    img = grade(Image.open(tmp).convert("RGB"), 7)
    glow = Image.new("L", img.size, 0)
    ImageDraw.Draw(glow).ellipse([150, 260, 650, 620], fill=150)
    img = Image.composite(Image.new("RGB", img.size, (120, 0, 0)), img, glow.filter(ImageFilter.GaussianBlur(80)))
    d = ImageDraw.Draw(img)
    centered(d, 400, 285, "भूत", 230, (235, 40, 40), 12)
    centered(d, 400, 600, name.upper(), 52, (235, 235, 235), 5)
    img.save(os.path.join(out, "avatar.png"))

    # banner 2560x1440 — only the centre 1546x423 is visible on every device
    visuals.procedural("abandoned haveli fort at night with trees and a ghost figure", (2560, 1440), 11, tmp)
    img = grade(Image.open(tmp).convert("RGB"), 11)
    ov = Image.new("RGBA", img.size, (0, 0, 0, 0))
    ImageDraw.Draw(ov).rounded_rectangle([507, 520, 2053, 920], radius=40, fill=(0, 0, 0, 140))
    img = Image.alpha_composite(img.convert("RGBA"), ov).convert("RGB")
    d = ImageDraw.Draw(img)
    centered(d, 1280, 545, name.upper(), 130, (235, 45, 45), 10)
    centered(d, 1280, 745, tagline, 64, (240, 240, 240), 6)
    centered(d, 1280, 845, "हर दिन 2 Shorts  •  हर सोम, बुध, शुक्र पूरी कहानी", 42, (200, 200, 205), 4)
    img.save(os.path.join(out, "banner.png"))
    os.remove(tmp)
    print("wrote", out)


if __name__ == "__main__":
    main()
