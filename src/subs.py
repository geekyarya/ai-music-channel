"""Devanagari subtitles timed with faster-whisper, rendered by ffmpeg/libass (correct Hindi shaping).

We already know the exact script, so whisper is only used for timing: its word timestamps inside each beat
are mapped onto the script's own words by character position (whisper's spelling doesn't matter)."""
from __future__ import annotations

import re

import numpy as np


def whisper_words(wav: str, model_name: str = "small") -> list[tuple[float, float, str]]:
    try:
        from faster_whisper import WhisperModel
        import subprocess
        raw = subprocess.run(["ffmpeg", "-loglevel", "error", "-i", wav, "-f", "f32le", "-ac", "1", "-ar", "16000",
                              "-"], capture_output=True, check=True).stdout
        audio = np.frombuffer(raw, dtype=np.float32).copy()  # decoded here: avoids PyAV version clashes
        m = WhisperModel(model_name, device="cpu", compute_type="int8")
        segs, _ = m.transcribe(audio, language="hi", word_timestamps=True, beam_size=1, vad_filter=False,
                               condition_on_previous_text=False)
        return [(w.start, w.end, w.word.strip()) for s in segs for w in (s.words or []) if w.word.strip()]
    except Exception as e:  # noqa: BLE001
        print(f"   ! faster-whisper failed ({type(e).__name__}: {e}); subtitles use even spacing")
        return []


def word_times(beats: list[dict], times: list[tuple[float, float]], ww) -> list[tuple[float, float, str, int]]:
    """(start, end, word, beat index) for every script word."""
    out = []
    for bi, (b, (s, e)) in enumerate(zip(beats, times)):
        words = b["text"].split()
        L = np.cumsum([0] + [len(w) + 1 for w in words]).astype(float)
        L /= L[-1]
        inside = [w for w in ww if s - 0.15 <= (w[0] + w[1]) / 2 <= e + 0.15]
        if len(inside) >= 2:
            c = np.cumsum([0] + [len(w[2]) + 1 for w in inside]).astype(float)
            c /= c[-1]
            xs = np.concatenate([c[:-1], [1.0]])
            ys = np.concatenate([[max(s, inside[0][0])], [w[0] for w in inside[1:]], [min(e, inside[-1][1])]])
            ys = np.maximum.accumulate(ys)
            t = np.interp(L, xs, ys)
        else:
            t = s + L * (e - s)
        for k, w in enumerate(words):
            out.append((float(t[k]), float(t[k + 1]), w, bi))
    return out


def chunks(wt, max_chars: int, max_words: int = 6) -> list[tuple[float, float, str]]:
    """Group words into short caption lines; break at punctuation or a new beat."""
    lines, cur = [], []
    for i, (s, e, w, bi) in enumerate(wt):
        cur.append((s, e, w, bi))
        text = " ".join(x[2] for x in cur)
        nxt = wt[i + 1] if i + 1 < len(wt) else None
        if (nxt is None or nxt[3] != bi or re.search(r"[।?!,.…]$", w) or len(cur) >= max_words
                or len(text) + 1 + len(nxt[2]) > max_chars):
            lines.append([cur[0][0], cur[-1][1], text])
            cur = []
    for k in range(len(lines) - 1):  # hold each line until the next starts (short gaps only)
        if lines[k + 1][0] - lines[k][1] < 0.6:
            lines[k][1] = lines[k + 1][0]
    return [tuple(x) for x in lines]


def _font(size: int, latin: bool = False):
    from PIL import ImageFont, features
    if not features.check("raqm"):  # without raqm, Hindi matras come out in the wrong order
        raise RuntimeError("Pillow has no raqm text shaping (install libraqm0); refusing to render broken Hindi")
    import render
    return ImageFont.truetype(render.font_path(True, latin), size, layout_engine=ImageFont.Layout.RAQM)


def _runs(text: str) -> list[tuple[str, bool]]:
    """Split into Devanagari / Latin runs (the Devanagari font has no Latin letters). Spaces, digits and
    punctuation stay with the run they are in."""
    out, cur, cur_latin = [], "", None
    for ch in text:
        deva = "\u0900" <= ch <= "\u097f" or ch in "\u200c\u200d"
        latin = (ch.isascii() and ch.isalpha()) or (not ch.isascii() and not deva and not ch.isspace())
        kind = True if latin else (False if deva else cur_latin)
        if cur and kind is not None and cur_latin is not None and kind != cur_latin:
            out.append((cur, cur_latin))
            cur = ""
        cur += ch
        cur_latin = kind if kind is not None else cur_latin
    if cur:
        out.append((cur, bool(cur_latin)))
    return out


def text_width(d, text: str, size: int) -> float:
    return sum(d.textlength(t, font=_font(size, lat)) for t, lat in _runs(text))


def draw_text(d, x: float, y: float, text: str, size: int, **kw) -> None:
    for t, lat in _runs(text):
        f = _font(size, lat)
        d.text((x, y), t, font=f, **kw)
        x += d.textlength(t, font=f)


def _wrap(d, text: str, size: int, max_w: int) -> list[str]:
    lines, cur = [], ""
    for w in text.split():
        nxt = (cur + " " + w).strip()
        if cur and text_width(d, nxt, size) > max_w:
            lines.append(cur)
            cur = w
        else:
            cur = nxt
    return lines + ([cur] if cur else [])


def _draw(active, W: int, H: int, vertical: bool):
    """One transparent full-frame PNG with every caption/title active in this interval."""
    from PIL import Image, ImageDraw
    img = Image.new("RGBA", (W, H), (0, 0, 0, 0))
    d = ImageDraw.Draw(img)
    base = 92 if vertical else 64
    spec = {  # style: (size, fill, stroke, anchor y, grows)
        "Sub": (base, (255, 255, 255), 7, int(H * 0.70) if vertical else H - 70, "up"),
        "Title": (int(base * 1.2), (235, 50, 50), 8, int(H * 0.09), "down"),
        "Small": (int(base * 0.5), (215, 215, 215), 4, H - int(H * 0.04), "up"),
    }
    for text, style in active:
        if style == "Subscribe":  # red YouTube-style SUBSCRIBE button + a bell, centred low in the frame
            size = int(base * 0.95)
            tw = text_width(d, text, size)
            bw, bh = tw + size * 1.4, size * 1.7
            x0, y0 = (W - bw) / 2, H * (0.80 if vertical else 0.70)
            d.rounded_rectangle([x0 + 6, y0 + 8, x0 + bw + 6, y0 + bh + 8], radius=bh / 2, fill=(0, 0, 0, 140))
            d.rounded_rectangle([x0, y0, x0 + bw, y0 + bh], radius=bh / 2, fill=(230, 30, 30, 255),
                                outline=(255, 255, 255, 255), width=5)
            draw_text(d, x0 + (bw - tw) / 2, y0 + (bh - size * 1.25) / 2, text, size, fill=(255, 255, 255))
            continue
        size, fill, stroke, y, grow = spec[style]
        lines = _wrap(d, text, size, W - 120)[:3]
        lh = int(size * 1.45)
        y0 = y - lh * len(lines) if grow == "up" else y
        for k, ln in enumerate(lines):
            x = (W - text_width(d, ln, size)) / 2
            draw_text(d, x + 3, y0 + k * lh + 4, ln, size, fill=(0, 0, 0, 150), stroke_width=stroke,
                      stroke_fill=(0, 0, 0, 150))
            draw_text(d, x, y0 + k * lh, ln, size, fill=fill, stroke_width=stroke, stroke_fill=(0, 0, 0))
    return img


def render_overlay(lines, extras, total: float, W: int, H: int, vertical: bool, tmp: str) -> str:
    """Captions + titles as a sequence of transparent PNGs, one per change, joined by an ffmpeg concat list
    (Pillow + raqm shapes Devanagari correctly; libass builds often misplace the ि matra)."""
    import os
    events = [(s, e, t, "Sub") for s, e, t in lines] + [tuple(x) for x in extras]
    cuts = sorted({0.0, total, *[min(total, max(0.0, x)) for ev in events for x in ev[:2]]})
    cache, entries = {}, []
    for a, b in zip(cuts, cuts[1:]):
        if b - a < 0.02:
            continue
        mid = (a + b) / 2
        key = tuple((t, st) for s, e, t, st in events if s <= mid < e)
        if key not in cache:
            path = os.path.join(tmp, f"ov_{len(cache):04d}.png")
            _draw(key, W, H, vertical).save(path)
            cache[key] = path
        entries.append((cache[key], b - a))
    lst = os.path.join(tmp, "overlay.txt")
    with open(lst, "w") as fh:
        for p, d in entries:
            fh.write(f"file '{os.path.abspath(p)}'\nduration {d:.3f}\n")
        fh.write(f"file '{os.path.abspath(entries[-1][0])}'\n")
    return lst
