"""Neon Ghost Radio — Hindi horror pipeline.

    python src/main.py --kind short [--short-type story|fact]     # 45-60 s Short + Reel
    python src/main.py --kind long  [--series yes|no]             # 8-12 min story (Friday: series part)
    add --no-upload for a dry run (everything is made, nothing is posted, history is not committed).
"""
from __future__ import annotations

import argparse
import datetime as dt
import json
import os
import random
import re
import subprocess
import sys

import yaml

sys.path.insert(0, os.path.dirname(os.path.abspath(__file__)))

import render  # noqa: E402
import subs  # noqa: E402
import visuals  # noqa: E402
import voice  # noqa: E402
import writer  # noqa: E402
import youtube  # noqa: E402

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
HISTORY = os.path.join(ROOT, "data", "history.json")
SHORT_KINDS = ("short_story", "short_fact")

OFFLINE_SPEC = {  # used with --offline (local tests without any LLM key)
    "kind": "short_story", "title": "रात 2:17 की घड़ी", "thumb_text": "2:17 का राज़", "topic": "offline sample",
    "characters": [{"name": "Riya", "look": "young Indian woman, 25, long black hair, grey shawl"}],
    "beats": [
        {"text": "क्या आपने कभी सोचा है कि आपके घर की घड़ी हर रात एक ही समय पर क्यों रुकती है?",
         "visual": "close-up of an old wall clock stopped at 2:17 in a dark room, moonlight through a window"},
        {"text": "रिया नए फ़्लैट में आई थी। पहली ही रात, ठीक दो बजकर सत्रह मिनट पर, घड़ी रुक गई।",
         "visual": "Riya standing in a dim new apartment at night, looking up at a wall clock, cold blue light"},
        {"text": "उसने बैटरी बदली, सुई घुमाई, पर अगली रात फिर वही हुआ।",
         "visual": "Riya's hands changing a clock battery under a flickering torch, shadows on the wall"},
        {"text": "तीसरी रात उसने कैमरा लगा दिया, और सुबह रिकॉर्डिंग देखते ही उसका दिल बैठ गया।",
         "visual": "a phone on a tripod recording a dark hallway, faint fog on the floor"},
        {"text": "दो बजकर सत्रह मिनट पर, घड़ी के नीचे एक परछाईं खड़ी थी, जो धीरे धीरे कैमरे की तरफ़ मुड़ी।",
         "visual": "a tall shadowy silhouette standing under a wall clock in a dark hallway, eerie"},
        {"text": "बिल्डिंग के गार्ड ने बताया, बीस साल पहले इस फ़्लैट में एक घड़ीसाज़ रहता था।",
         "visual": "an old security guard with a torch at a building gate at night, fog"},
        {"text": "और जिस रात वो गायब हुआ, उसकी आख़िरी घड़ी दो बजकर सत्रह मिनट पर रुकी थी।",
         "visual": "an old clockmaker's workbench covered in dust, a single clock stopped, candle light"},
        {"text": "आज रात रिया जागती रही। घड़ी नहीं रुकी… पर किसी ने उसके कान में धीरे से कहा, समय हो गया।",
         "visual": "Riya in bed wide-eyed in the dark, a pale hand near her shoulder, moonlight, extreme dread"},
    ],
    "description": "एक घड़ी जो हर रात एक ही समय पर रुकती है। आख़िर क्यों?", "tags": ["hindi horror story"],
    "ambience": "rain",
}


def load_history() -> list[dict]:
    try:
        with open(HISTORY) as fh:
            return json.load(fh)
    except FileNotFoundError:
        return []


def _since(entries, start):
    out = []
    for h in entries:
        try:
            if dt.datetime.fromisoformat(h["ts"].replace("Z", "+00:00")) >= start:
                out.append(h)
        except (KeyError, ValueError):
            pass
    return out


def should_skip(history: list[dict], cfg: dict, kind: str) -> str | None:
    from zoneinfo import ZoneInfo
    now = dt.datetime.now(dt.timezone.utc)
    pt = now.astimezone(ZoneInfo("America/Los_Angeles"))
    quota_start = pt.replace(hour=0, minute=0, second=0, microsecond=0).astimezone(dt.timezone.utc)
    used = sum(bool(h.get("video_id")) + bool(h.get("short_id")) for h in _since(history, quota_start))
    if used + 1 > int(cfg["youtube"].get("daily_upload_limit", 6)):
        return f"YouTube's daily upload quota is used ({used} uploads since midnight Pacific)"
    if os.environ.get("GITHUB_EVENT_NAME") == "schedule":  # GitHub sometimes starts crons hours late
        sc = cfg["schedule"]
        hm = sc["short_slots_utc"] if kind == "short" else [sc["long_slot_utc"]]
        slots = [dt.datetime.combine(now.date() - dt.timedelta(days=d), dt.time(h, m), dt.timezone.utc)
                 for d in (0, 1) for h, m in hm]
        slot = max((x for x in slots if x <= now), default=None)
        if slot is None:
            return f"no {kind} slots are scheduled" if not hm else None
        kinds = SHORT_KINDS if kind == "short" else ("long",)
        if any(h.get("kind") in kinds for h in _since(history, slot)):
            return f"this {kind} slot ({slot:%a %H:%M} UTC) was already made (scheduled run started late)"
    return None


def pick_short_type(history: list[dict]) -> str:
    """Alternate rule-story Shorts and folk-belief ("lore") Shorts."""
    last = next((h for h in reversed(history) if h.get("kind") in SHORT_KINDS), {})
    return "story" if last.get("short_type") == "lore" else "lore"


def narrator(cfg: dict, seed: int) -> dict:
    v = cfg["voices"]
    w = v.get("narrator_weights", {"male": 1, "female": 1})
    who = random.Random(seed).choices(list(w), weights=list(w.values()))[0]
    return {**v[who], "who": who}


def _hashtags(spec: dict, cfg: dict, extra=()) -> list[str]:
    tags = list(cfg["youtube"]["hashtags"]) + list(extra)
    return list(dict.fromkeys(t if t.startswith("#") else "#" + t for t in tags))


def metadata(spec: dict, cfg: dict, chapters: list[tuple[float, str]] | None = None) -> dict:
    disclose = cfg["channel"].get("disclose_ai", False)
    eng = cfg["youtube"].get("engagement_line", "")
    src = f"📚 स्रोत (Source): {spec['source_url']}" if spec.get("source_url") else ""
    ai = "ℹ️ इस वीडियो के दृश्य और आवाज़ AI से बनाए गए हैं।" if disclose else ""
    fiction = "⚠️ यह एक काल्पनिक कहानी है। इसके पात्र और घटनाएँ काल्पनिक हैं।" if spec["kind"] in (
        "short_story", "long") else ""
    tags = cfg["youtube"]["default_tags"] + spec.get("tags", [])
    if spec["kind"] == "short_fact":
        tags += ["real horror facts", "sach", "haunted places india", "unsolved mysteries", spec.get("wiki_title", "")]
    if spec["kind"].startswith("short"):
        series = "#सच" if spec["kind"] == "short_fact" else "#डरावनीकहानी"
        ht = _hashtags(spec, cfg, [series, "#shorts"])
        title = f"{spec.get('yt_title') or spec['title']} #shorts"
        desc = "\n\n".join(filter(None, [spec["description"], src, eng, fiction, ai, " ".join(ht)]))
        caption = "\n\n".join(filter(None, [
            f"{spec['title']} 👻", spec["description"], src.replace("📚 ", "") if src else "", eng,
            f"पूरी कहानियाँ YouTube पर: {cfg['channel']['name']} 🔗 link in bio", ai,
            " ".join(list(dict.fromkeys(ht[:-1] + cfg["instagram"]["hashtags"]))[:25])]))
        return {"title": title[:100], "description": desc, "tags": tags + ["shorts"], "caption": caption}
    ch = ""
    if chapters and len(chapters) >= 3:
        ch = "⏱️ अध्याय\n" + "\n".join(f"{int(t // 60):02d}:{int(t % 60):02d} {name}" for t, name in chapters)
    if spec.get("format") == "sleep":
        ht = _hashtags(spec, cfg, ["#SleepSpecial", "#HindiMystery", "#SleepStory", "#Rahasya"])
        tags = [t for t in tags if "horror" not in t.lower() and "bhoot" not in t.lower()] + [
            "sleep special", "sleep story hindi", "mystery in hindi", "unsolved mysteries hindi", "rahasya",
            "bedtime story hindi", "calm narration"] + spec.get("wiki_titles", [])
        srcs = "📚 स्रोत (Sources): " + " • ".join(f"{a['title']} — {a['url']}" for a in spec.get("sources", []))
        intro = "🌙 आराम से लेट जाइए, लाइट धीमी कीजिए… और सुनिए दुनिया के सबसे अनोखे रहस्य।"
        desc = "\n\n".join(filter(None, [spec["description"], intro, ch, srcs,
                                          "कौन सा रहस्य आपको सबसे दिलचस्प लगा? कमेंट में बताइए 👇", ai,
                                          " ".join(ht)]))
        return {"title": spec["title"][:100], "description": desc, "tags": list(dict.fromkeys(tags))[:30],
                "caption": _reel_caption(spec, cfg, ["#sleepstory", "#mystery", "#rahasya"])}
    if spec.get("thumb_style") == "rkk":
        ht = _hashtags(spec, cfg, ["#HindiHorrorStory", "#BhootKiKahani", "#RaatKiKahani"])
        best = ("🎧 BEST EXPERIENCE\n• Raat ko dekho, light band karke\n• Headphones zaroor lagao — har awaaz ka matlab "
                "hai\n• Akele dekhoge toh zyada maza aayega (ya zyada darr lagega 😅)")
        ask = ("Kaunsa level sabse darawna laga? Comment mein level number likho: 1, 2, 3 ya 4 👇"
               if spec.get("format") == "levels" else "Aap hote toh kya karte? Comment mein zaroor batao 👇")
        sub = "Aisi aur kahaniyon ke liye channel Subscribe karo aur 🔔 dabao."
        note = ("⚠️ Yeh kahani poori tarah kalpanik (fictional) hai. Lok-kathaon aur manyataon se prerit — "
                "inhe sach na maanein.")
        desc = "\n\n".join(filter(None, [spec["description"], best, ch.replace("⏱️ अध्याय", "⏱️ Chapters"), ask,
                                          sub, note, ai, " ".join(ht)]))
        tags += ["hindi horror story", "horror kahani", "bhoot ki kahani", "darawni kahani", "raat ki kahani",
                 "hindi horror animation", "horror story in hindi"]
        return {"title": spec["title"][:100], "description": desc, "tags": list(dict.fromkeys(tags))[:30],
                "caption": _reel_caption(spec, cfg, ["#horrorkahani"])}
    ht = _hashtags(spec, cfg, ["#HindiHorrorStory", "#BhootKiKahani"])
    s = spec.get("series")
    if s:
        tags += ["horror series", "hindi horror series", f"part {s['part']}"]
        nxt = "अगला भाग जल्द ही — चैनल Subscribe कर लीजिए 🔔" if s.get("entity") else "अगला भाग अगले शुक्रवार।"
        series_line = (f"📺 यह सीरीज़ \"{s.get('entity') or s['series_title']}\" का भाग {s['part']}/{s['parts']} है। "
                       + (nxt if s["part"] < s["parts"] else "यह अंतिम भाग है।"))
        if s.get("entity"):
            tags += [s["entity"].lower(), f"{s['entity'].lower()} part {s['part']}", "hindi horror story",
                     "horror story in hindi", "real horror story"]
    else:
        series_line = ""
    desc = "\n\n".join(filter(None, [spec["description"], series_line, ch, eng, fiction, ai, " ".join(ht)]))
    return {"title": spec["title"][:100], "description": desc, "tags": tags,
            "caption": _reel_caption(spec, cfg, ["#horrorseries"])}


def _reel_caption(spec: dict, cfg: dict, extra: list[str]) -> str:
    ht = list(dict.fromkeys(list(cfg["instagram"]["hashtags"]) + extra))[:20]
    return "\n\n".join(filter(None, [
        f"{spec['title']} 👻", spec.get("description", ""),
        f"▶️ पूरी कहानी YouTube पर: {cfg['channel']['name']} 🔗 link in bio",
        cfg["youtube"].get("engagement_line", ""), " ".join(ht)]))


def teaser(spec: dict, cfg: dict, out: str, paths: list[str], times: list[tuple[float, float]], wt, audio: str,
           tmp: str) -> str | None:
    """60-90 s vertical Reel cut from a long video's opening (Instagram/Facebook can't take 20-50 min videos):
    the same pictures on a blurred backdrop, word-timed captions, then "full story on YouTube"."""
    from PIL import Image, ImageFilter
    try:
        beats = spec["beats"]
        first = 0
        if spec.get("format") == "sleep":  # skip the "get comfortable" welcome: start with the first mystery
            first = next((i for i, b in enumerate(beats) if b.get("scene", 0) >= 1), 0)
        t0 = times[first][0]
        last = first
        while last + 1 < len(beats) and times[last][1] - t0 < 58:
            last += 1
        while last > first and times[last][1] - t0 > 88:
            last -= 1
        t1 = times[last][1] + 0.4
        dur = t1 - t0 + 3.5  # + end card
        W, H = 1080, 1920
        d = os.path.join(tmp, "teaser")
        os.makedirs(d, exist_ok=True)
        frames = []
        for i in range(first, last + 1):
            im = Image.open(paths[i]).convert("RGB")
            bg = im.resize((round(im.width * H / im.height), H)).crop((0, 0, W, H)).filter(ImageFilter.GaussianBlur(28))
            bg = Image.eval(bg, lambda x: int(x * 0.45))
            fg = im.resize((W, round(im.height * W / im.width)), Image.LANCZOS)
            bg.paste(fg, (0, (H - fg.height) // 2 - 80))
            frames.append(os.path.join(d, f"v_{i:03d}.jpg"))
            bg.save(frames[-1], quality=92)
        starts = [times[i][0] - t0 for i in range(first, last + 1)]
        lines = [(a - t0, b - t0, txt) for a, b, txt in subs.chunks(wt, max_chars=20, max_words=5)
                 if t0 - 0.05 <= a < t1]
        ser = spec.get("series") or {}
        head = f"{ser['entity']} • भाग {ser['part']}" if ser.get("entity") else spec["title"].split("(")[0].strip()
        extras = [(0.0, 3.4, head, "Title"), (t1 - t0, dur, "पूरी कहानी YouTube पर • link in bio", "Title")]
        overlay = subs.render_overlay(lines, extras, dur, W, H, True, d)
        aud = os.path.join(d, "audio.wav")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-ss", f"{t0:.2f}", "-t", f"{dur:.2f}", "-i", audio,
                        "-af", f"afade=t=out:st={dur - 2.5:.2f}:d=2.5,apad", "-t", f"{dur:.2f}", aud], check=True)
        mp4 = render.assemble(frames, starts, dur, overlay, aud, os.path.join(out, "reel.mp4"), W, H, d, crf=20,
                              calm=spec.get("format") == "sleep")
        print(f"   teaser Reel: {dur:.0f}s (beats {first + 1}-{last + 1})")
        return mp4
    except Exception as e:  # noqa: BLE001
        print(f"::warning::teaser Reel failed: {type(e).__name__}: {str(e)[:300]}")
        return None


def make(spec: dict, cfg: dict, out: str, images_backends=None) -> dict:
    vertical = spec["kind"].startswith("short")
    fmt = spec.get("format", "")
    c = cfg["short"] if vertical else (cfg.get("formats", {}).get(fmt) or cfg["long"])
    c = {**cfg["long"], **c} if not vertical else c
    sleep = fmt == "sleep"
    W, H = c["width"], c["height"]
    seed = random.randint(1, 10 ** 9)
    tmp = os.path.join(out, "parts")
    os.makedirs(tmp, exist_ok=True)

    v = narrator(cfg, seed)
    if sleep:
        v = {**cfg["voices"]["male"], "who": "male"}
    size = (768, 1344) if vertical else (1344, 768)
    engine = dict(cfg.get("narrator") or {})
    pre = None
    backends = images_backends or cfg["images"]["backends"]
    if not vertical and engine.get("engine") == "parler" and "kaggle" in backends:
        # long video: one free Kaggle GPU session voices every line and draws every picture
        print(f"🎙️🖼️  Kaggle GPU: voice ({len(voice.pieces(spec['beats']))} lines) + {len(spec['beats'])} pictures…")
        im = cfg["images"]
        pre = visuals.gpu_prefetch(spec, cfg, os.path.join(out, "images"), size,
                                   voice.gpu_lines(spec["beats"], engine),
                                   im.get("kaggle_wait_minutes_sleep", 230) if sleep else im["kaggle_wait_minutes_long"])
        engine["gpu_clips"] = pre["voice"]
    print(f"🎙️  narrating {len(spec['beats'])} beats ({v['who']} voice {v['voice']})…")
    nar = voice.narrate(spec["beats"], v, tmp, engine=engine)
    lo, hi = (c["min_seconds"], c["max_seconds"]) if vertical else (c["min_minutes"] * 60, c["max_minutes"] * 60)
    tempo = 1.0
    if nar["total"] > hi:
        tempo = min(nar["total"] / hi, 1.22 if vertical else 1.1)
    elif nar["total"] < lo:
        tempo = max(nar["total"] / lo, 0.88 if vertical else 0.92)
    nar = voice.retime(nar, tempo, tmp)
    print(f"   narration {nar['total']:.1f}s (tempo ×{tempo:.2f})")
    if not lo * 0.9 <= nar["total"] <= hi * 1.05:
        print(f"::warning::length {nar['total']:.0f}s is outside the {lo:.0f}-{hi:.0f}s target")

    starts = [a for a, _ in nar["times"]]
    first = [i for i, b in enumerate(spec["beats"]) if i == 0 or b.get("scene") != spec["beats"][i - 1].get("scene")]
    scene_starts = [starts[i] for i in first]
    booms = [nar["times"][-1][0]] if vertical else scene_starts[1:] + [nar["times"][-1][0]]
    if sleep:
        booms = []
    amb = voice.ambience(spec["ambience"], nar["total"], seed, booms)
    fx = voice.light_room if nar.get("engine") == "parler" else voice.eerie
    wet = fx(nar["wav"], os.path.join(tmp, "voice_wet.wav"))
    audio = voice.mix(wet, amb, os.path.join(tmp, "audio.wav"))

    print("📝 timing subtitles (faster-whisper)…")
    ww = subs.whisper_words(nar["wav"], cfg["subtitles"].get("whisper_model", "small"))
    wt = subs.word_times(spec["beats"], nar["times"], ww)
    lines = subs.chunks(wt, max_chars=20 if vertical else 44, max_words=5 if vertical else 8)
    total = nar["total"]
    opening = spec["title"].replace(" #shorts", "")
    if spec.get("series", {}).get("entity"):
        opening = f"{spec['series']['entity']} • भाग {spec['series']['part']}"
    elif sleep:
        opening = spec.get("scenes", [""])[0] or "Sleep Special"
    extras = [(0.0, 3.4 if vertical else 6.0, opening, "Title")]
    chapters = []
    if vertical:
        if spec["kind"] == "short_fact":
            extras.append((max(0.0, total - 4.0), total, "स्रोत — Wikipedia: " + spec["wiki_title"], "Small"))
        # subscribe ask: the spoken last line + a red SUBSCRIBE button for the last few seconds
        cta_t = nar["times"][-1][0] if spec["beats"][-1].get("cta") else max(0.0, total - 4.0)
        extras.append((max(0.0, cta_t - 0.2), total, "SUBSCRIBE करें", "Subscribe"))
    else:
        for k, i in enumerate(first):
            t = starts[i]
            sc = spec["beats"][i].get("scene", k)
            name = spec["scenes"][sc] if sc < len(spec.get("scenes", [])) else f"अध्याय {k + 1}"
            if any(name == n for _, n in chapters):  # the LLM sometimes repeats a chapter title
                name = f"{name} ({sum(n.startswith(name) for _, n in chapters) + 1})"
            chapters.append((0.0 if k == 0 else t, name))
            if k > 0:
                extras.append((t, t + 3.0, name, "Title"))
        end = ("शुभ रात्रि 🌙 • Subscribe करें" if sleep else
               "अगला भाग जल्द • Subscribe करें 🔔" if spec.get("series") else
               "कहानी पसंद आई? Subscribe करें • नई कहानी जल्द")
        extras.append((max(0.0, total - 6.0), total, end, "Small"))
    overlay = subs.render_overlay(lines, extras, total, W, H, vertical, tmp)

    print("🖼️  pictures…")
    vis = visuals.make(spec, cfg, os.path.join(out, "images"), size, "long" if not vertical else "short",
                       backends=images_backends, prefetched=pre)

    print("🎬 rendering…")
    reel = None if vertical else teaser(spec, cfg, out, vis["paths"], nar["times"], wt, audio, tmp)
    big = total > 15 * 60
    mp4 = render.assemble(vis["paths"], starts, total, overlay, audio, os.path.join(out, "video.mp4"), W, H, tmp,
                          crf=19 if vertical else (21 if big else 20), fps=24 if big else render.FPS, fast=big,
                          calm=sleep)
    thumb_img = vis["paths"][min(len(vis["paths"]) - 1, len(vis["paths"]) // 3 if not vertical else 0)]
    if spec.get("thumb_style") == "rkk":
        cands = list((pre or {}).get("thumbs") or []) + [vis["paths"][i] for i in
                                                         range(0, len(vis["paths"]), max(1, len(vis["paths"]) // 6))]
        thumb = render.thumbnail_rkk(cands or [thumb_img], spec.get("thumb_words", ""), spec.get("thumb_side", ""),
                                     os.path.join(out, "thumbnail.jpg"))
    elif spec.get("thumb_words") or spec.get("thumb_label"):
        cands = list((pre or {}).get("thumbs") or []) + [vis["paths"][i] for i in
                                                         range(0, len(vis["paths"]), max(1, len(vis["paths"]) // 6))]
        thumb = render.thumbnail_doc(cands or [thumb_img], spec.get("thumb_words", ""), spec.get("thumb_label", ""),
                                     os.path.join(out, "thumbnail.jpg"), spec.get("thumb_big", ""))
    else:
        badge = f"भाग {spec['series']['part']}" if spec.get("series") else ("सच" if spec["kind"] == "short_fact" else "")
        thumb = render.thumbnail(thumb_img, spec["thumb_text"], os.path.join(out, "thumbnail.jpg"), badge)
    return {"video": mp4, "thumb": thumb, "total": total, "chapters": chapters, "images": vis["used"], "reel": reel,
            "voice": f"parler:{cfg['narrator'].get('speaker', 'Aman')}" if nar.get("engine") == "parler" else v["voice"]}


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--kind", choices=["short", "long"])
    ap.add_argument("--publish", metavar="DIR", help="post an already-made video (a dry run's artifact folder)")
    ap.add_argument("--meta-only", action="store_true",
                    help="with --publish: post only to Instagram/Facebook (it is already on YouTube)")
    ap.add_argument("--trim-right", type=int, default=0, help="with --publish: crop N px off the right edge")
    ap.add_argument("--short-type", choices=["auto", "story", "lore", "fact"], default="auto")
    ap.add_argument("--series", choices=["auto", "yes", "no"], default="auto")
    ap.add_argument("--format", choices=["auto", "kahani", "levels", "series", "sleep", "story"], default="auto",
                    help="long video format (auto = config schedule.long_plan for today)")
    ap.add_argument("--no-upload", action="store_true")
    ap.add_argument("--offline", action="store_true", help="built-in sample script, no LLM")
    ap.add_argument("--images", help="comma list of image backends to try, e.g. procedural")
    args = ap.parse_args()

    with open(os.path.join(ROOT, "config.yaml")) as fh:
        cfg = yaml.safe_load(fh)
    history = load_history()
    if args.publish:
        return publish_existing(args, cfg, history)
    if not args.kind:
        ap.error("--kind is required")
    if not args.no_upload:
        reason = should_skip(history, cfg, args.kind)
        if reason:
            print(f"::notice::Skipping this run: {reason}")
            return

    print("✍️  writing…")
    if args.offline:
        spec = writer.add_subscribe(json.loads(json.dumps(OFFLINE_SPEC)))
    elif args.kind == "short":
        st = pick_short_type(history) if args.short_type == "auto" else args.short_type
        spec = writer.fact_short(cfg, history) if st == "fact" else writer.story_short(cfg, history, lore=st == "lore")
        spec["short_type"] = st
    else:
        sc = cfg["schedule"]
        fmt = args.format
        if fmt == "auto":
            fmt = str((sc.get("long_plan") or {}).get(dt.datetime.now(dt.timezone.utc).weekday(), "story"))
        print(f"   format: {fmt}")
        if fmt == "kahani":
            spec = writer.long_story(cfg, history, None, cfg["formats"]["kahani"])
        elif fmt == "levels":
            spec = writer.levels_episode(cfg, history)
        elif fmt == "sleep":
            spec = writer.sleep_special(cfg, history)
        elif fmt == "series":
            f = cfg["formats"]["series"]
            spec = writer.long_story(cfg, history, writer.next_series(history, int(f["parts"]), named=True), f)
        else:
            series = args.series == "yes" or (args.series == "auto"
                                              and dt.datetime.now(dt.timezone.utc).weekday() == sc["series_day"])
            spec = writer.long_story(cfg, history,
                                     writer.next_series(history, sc["series_parts"]) if series else None)
    print(f"   [{spec['kind']}] {spec['title']} — {spec['topic']}")

    slug = re.sub(r"[^a-z0-9]+", "-", spec["topic"].lower()).strip("-")[:40] or "video"
    out = os.path.join(ROOT, "out", f"{dt.datetime.now(dt.timezone.utc):%Y-%m-%d-%H%M}-{slug}")
    os.makedirs(out, exist_ok=True)
    with open(os.path.join(out, "script.json"), "w") as fh:
        json.dump(spec, fh, ensure_ascii=False, indent=1)

    backends = [b.strip() for b in args.images.split(",")] if args.images else None
    made = make(spec, cfg, out, backends)
    meta = metadata(spec, cfg, made["chapters"])
    with open(os.path.join(out, "metadata.json"), "w") as fh:
        json.dump({**meta, "seconds": round(made["total"], 1), "images": made["images"], "voice": made["voice"]},
                  fh, ensure_ascii=False, indent=1)
    print(f"   video: {made['total']:.1f}s, images {made['images']}")

    args.reel = made.get("reel")
    publish(args, cfg, history, spec, meta, made["video"], made["thumb"], made["total"], made["images"], out)


def publish(args, cfg, history, spec, meta, video, thumb, total, images, out):
    """Upload (unless --no-upload), append the history entry, exit 1 if any platform failed."""
    errors, video_id, ig, fb = [], None, None, None
    if args.no_upload:
        print("⏭  dry run: nothing uploaded")
    else:
        if getattr(args, "meta_only", False):
            video_id = getattr(args, "known_video_id", None)
        elif not youtube.have_credentials():
            errors.append("YouTube secrets missing")
        else:
            try:
                print("📤 YouTube…")
                video_id = youtube.upload(video, None if args.kind == "short" else thumb,
                                          meta["title"], meta["description"], meta["tags"], cfg, language="hi")
            except Exception as e:  # noqa: BLE001
                errors.append(f"YouTube: {e}")
        reel = video if args.kind == "short" else getattr(args, "reel", None)
        if reel:
            import facebook
            import instagram
            if cfg["instagram"].get("enabled", True) and instagram.have_credentials():
                try:
                    print("📤 Instagram Reel…")
                    ig = instagram.post_reel(reel, meta["caption"], cfg)
                except Exception as e:  # noqa: BLE001
                    errors.append(f"Instagram: {e}")
            if cfg["facebook"].get("enabled", True) and facebook.have_credentials():
                try:
                    print("📤 Facebook Reel…")
                    fb = facebook.post_reel(reel, meta["caption"], cfg)
                except Exception as e:  # noqa: BLE001  (Facebook is extra: never fail a posted video over it)
                    print(f"::warning::Facebook: {str(e)[:300]}")

    entry = {"date": dt.date.today().isoformat(), "ts": dt.datetime.now(dt.timezone.utc).isoformat(timespec="seconds"),
             "kind": spec["kind"], "title": spec["title"], "topic": spec["topic"], "seed": spec.get("seed", ""),
             "seconds": round(total), "images": images, "video_id": video_id,
             "instagram": ig, "facebook": fb}
    for k in ("wiki_title", "source_url", "format", "theme", "wiki_titles", "short_type"):
        if spec.get(k):
            entry[k] = spec[k]
    if spec.get("series"):
        entry["series"] = spec["series"]
    history.append(entry)
    os.makedirs(os.path.dirname(HISTORY), exist_ok=True)
    with open(HISTORY, "w") as fh:
        json.dump(history, fh, ensure_ascii=False, indent=2)
    for e in errors:
        print(f"::error::{e}")
    print(f"🎉 done → {out}")
    if errors:
        sys.exit(1)


def publish_existing(args, cfg, history):
    """--publish DIR: post a video that an earlier dry run already made (DIR holds video.mp4, script.json,
    metadata.json, as in the horror-N artifact), so exactly what was reviewed goes out."""
    d = args.publish
    spec = json.load(open(os.path.join(d, "script.json")))
    meta = json.load(open(os.path.join(d, "metadata.json")))
    video = os.path.join(d, "video.mp4")
    if args.trim_right:  # cover a bad edge strip from an older render: crop it and scale back
        import subprocess
        fixed = os.path.join(d, "video_fixed.mp4")
        subprocess.run(["ffmpeg", "-y", "-loglevel", "error", "-i", video, "-vf",
                        f"crop=iw-{args.trim_right}:ih:0:0,scale=1080:1920,setsar=1", "-c:v", "libx264", "-crf", "19",
                        "-preset", "medium", "-pix_fmt", "yuv420p", "-c:a", "copy", fixed], check=True)
        video = fixed
    old = [h for h in history if h.get("topic") == spec["topic"]]
    if args.meta_only:
        if any(h.get("instagram") for h in old):
            print(f"::notice::Already on Instagram: {spec['title']}")
            return
        args.known_video_id = next((h.get("video_id") for h in old if h.get("video_id")), None)
        history[:] = [h for h in history if h.get("topic") != spec["topic"]]  # replaced by the entry below
    elif any(h.get("video_id") or h.get("instagram") for h in old):
        print(f"::notice::Already posted: {spec['title']}")
        return
    kind = "short" if spec["kind"].startswith("short") else "long"
    args.kind = kind
    reason = None if args.no_upload or args.meta_only else should_skip(history, cfg, kind)
    if reason:
        print(f"::notice::Not publishing: {reason}")
        return
    thumb = os.path.join(d, "thumbnail.jpg")
    args.reel = os.path.join(d, "reel.mp4") if os.path.exists(os.path.join(d, "reel.mp4")) else None
    print(f"📦 publishing reviewed video: [{spec['kind']}] {spec['title']}")
    publish(args, cfg, history, spec, meta, video, thumb if os.path.exists(thumb) else None,
            meta.get("seconds", 0), meta.get("images", {}), d)


if __name__ == "__main__":
    main()
