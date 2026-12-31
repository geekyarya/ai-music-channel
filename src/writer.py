"""Hindi horror scripts from the free LLM chain: story Shorts, Wikipedia-grounded fact Shorts ("सच"),
8–12 minute long stories and the weekly multi-part series.

Every script is a list of "beats": one line of narration (Devanagari) + one English picture prompt.
"""
from __future__ import annotations

import random
import re

import wiki
from llm import chat_json

RULES = """Language: natural spoken Hindi (Hindustani) in Devanagari script only. Everyday English words Indians use
(phone, hostel, highway, torch) are fine but write them in Devanagari. Short, clear sentences that sound good read
aloud by a horror storyteller. Numbers as words or digits, no symbols.
Content rules (strict): family-friendly horror — suspense, dread, atmosphere, the unexplained. NO gore, blood,
wounds, torture, self-harm or suicide details, sexual content, or cruelty to animals. Never mock or blame real
victims; speak respectfully of real deaths. No real living people, no politicians, no caste or religion bashing,
no claims that a real religion/community is evil. Do not present superstition as proven fact.
Pictures ("visual"): ENGLISH prompt for ONE still frame, max 40 words: who/what is in it (name recurring
characters exactly as in "characters"), the place, the light, the camera angle. Show dread with shadows, fog,
silhouettes, empty places and faces in fear — never gore, never corpses, never text or signs."""

CRAFT = """Storytelling (the way the biggest Hindi horror and mystery YouTubers tell it): the narrator is a person
telling a friend late at night what happened, close and personal — "ये बात मुझे मेरे एक दोस्त ने बताई थी...",
"अब आप सोच रहे होंगे...", "लेकिन रुकिए, कहानी यहीं खत्म नहीं होती", "और यहीं से सब कुछ बदल गया". Open with the
most chilling moment or an unsettling question in the very first sentence, then the question the whole story
answers. Use concrete details the listener can picture (a time, a place, a sound, a smell, the cold). In long
stories end every chapter on a mini-cliffhanger that pulls into the next one, and re-hook once in the middle
("और जो सबसे डरावनी बात है, वो मैं आपको आगे बताऊँगा"). End on the twist, then one line that invites comments.
All wording must be your own."""

SYSTEM_STORY = ("You are the head writer of a hit Hindi horror storytelling channel. You write ORIGINAL stories "
                "with a strong hook in the first line, rising dread, sensory details (sounds, smells, cold), and a "
                "chilling twist at the end. Reply with JSON only.\n" + RULES + "\n" + CRAFT)

SYSTEM_FACT = ("You write a Hindi channel's 'सच' series: real haunted places, unsolved mysteries, creepy science "
               "and dark history, told like a campfire story but 100% factually accurate. You ONLY use facts "
               "that are stated in the SOURCE text you are given; legends and ghost stories must be framed as "
               "legends ('कहा जाता है', 'लोगों का मानना है'), never as proven. Tell it as a curious investigator who "
               "went down a rabbit hole and is telling a friend what he found: what the legend says, then what is "
               "actually recorded, saying clearly what is proven and what is still unknown. Reply with JSON only.\n"
               + RULES)

SYSTEM_CHECK = ("You are a strict fact-checker for a Hindi documentary channel. Compare a Hindi script with its "
                "SOURCE text. Reply with JSON only.")

STORY_SEEDS = [
    "a night bus on an empty highway", "an old haveli bought at a strange low price", "a hostel room that stays locked",
    "a peepal tree at the village edge", "a wrong-number call at 3 a.m.", "a mirror in grandmother's room",
    "a stepwell where voices echo back", "a night shift at a hospital morgue door (no gore)",
    "a wedding procession that passes at midnight", "a railway station that is not on any map",
    "a doll that keeps changing rooms", "a lift that stops on a floor that does not exist",
    "a radio that plays a dead station", "a lighthouse keeper's diary", "a village where no one sleeps on Amavasya",
    "a photographer's last film roll", "a CCTV camera in an empty office", "a forest rest house in the rain",
    "a child's imaginary friend", "a well that whispers names", "a tea garden bungalow in the fog",
    "a ferry crossing at night", "a temple bell ringing by itself", "an old cinema hall's last show",
    "a GPS that leads to a cremation ground", "a house where the clocks stop at 2:17",
    "a hill road with a woman asking for a lift", "a school exam hall after dark", "an abandoned textile mill",
    "a boat that returns without its fisherman", "a toy shop that opens only at night",
    "a voice note from a missing friend", "a painting whose eyes follow", "a snow-bound army post",
    "a desert fort's locked chamber", "a ventriloquist's old trunk", "a new flat on the 13th floor",
    "a phone camera that shows someone behind you",
]


def _recent(history: list[dict], kinds: tuple, n: int = 60) -> list[str]:
    return [h.get("topic") or h.get("title", "") for h in history if h.get("kind") in kinds][-n:]


MOODS = ("calm", "curious", "tense", "fast", "whisper", "reveal")
DELIVERY = """Delivery: tell it like a gripping storyteller sitting with friends at night, not a newsreader. Give every
beat a "mood" that sets how the narrator speaks it: "curious" (intriguing hook or question, drawing people in),
"calm" (setting the scene), "tense" (dread building), "fast" (panic, running, things happening quickly),
"whisper" (a secret or a creepy small detail, said softly), "reveal" (the twist or the punch line, slow and low).
Vary the moods like a real story's rhythm. Use "..." inside a line where the narrator should pause for effect."""


def _clean_beats(beats, min_n=3) -> list[dict]:
    out = []
    for b in beats or []:
        t = re.sub(r"\s+", " ", str(b.get("text") or "")).strip()
        v = str(b.get("visual") or "").strip()
        m = str(b.get("mood") or "").strip().lower()
        if t and v:
            out.append({"text": t, "visual": v, **({"mood": m} if m in MOODS else {})})
    if len(out) < min_n:
        raise ValueError(f"script has only {len(out)} usable beats")
    return out


def _words(beats) -> int:
    return sum(len(b["text"].split()) for b in beats)


def _common(spec: dict) -> dict:
    spec["title"] = re.sub(r'[<>"#]', "", str(spec.get("title") or "")).strip()[:70]
    spec["thumb_text"] = str(spec.get("thumb_text") or spec["title"]).strip()[:30]
    spec["description"] = str(spec.get("description") or "").strip()
    spec["tags"] = [str(t).lstrip("#").strip() for t in spec.get("tags", []) if str(t).strip()][:12]
    spec["ambience"] = spec.get("ambience") if spec.get("ambience") in ("rain", "wind", "night", "static") else "wind"
    spec["characters"] = [c for c in spec.get("characters", []) if isinstance(c, dict) and c.get("name")][:4]
    spec["topic"] = str(spec.get("topic") or spec["title"])[:200]
    return spec


JSON_SHORT = """{
  "title": "Hindi title in Devanagari, max 55 characters, creates curiosity (no clickbait lies)",
  "thumb_text": "2-3 Hindi words for the cover",
  "topic": "one-line English summary (used to avoid repeats)",
  "characters": [{"name": "English name used in visuals", "look": "English: age, face, clothes (max 20 words)"}],
  "beats": [{"text": "Hindi narration, 13-19 words", "mood": "curious|calm|tense|fast|whisper|reveal", "visual": "English picture prompt"}],
  "description": "2 Hindi sentences for YouTube/Instagram",
  "tags": ["6-8 English or Hinglish search tags"],
  "ambience": "rain | wind | night | static"
}"""


def story_short(cfg: dict, history: list[dict]) -> dict:
    lo, hi = cfg["short"]["words"]
    used = _recent(history, ("short_story", "long"))
    seeds = [s for s in STORY_SEEDS if s not in " ".join(h.get("seed", "") for h in history[-40:])] or STORY_SEEDS
    seed = random.choice(seeds)
    user = f"""Write ONE original Hindi horror micro-story for a 50-second YouTube Short / Instagram Reel.
Inspiration (use loosely): {seed}
Do NOT repeat these earlier stories: {"; ".join(used[-40:]) or "none"}
Total narration {lo}-{hi} Hindi words in 8-10 beats. Beat 1 is a gripping hook (a question or a shocking line).
The last beat is a chilling twist that makes people comment.
{DELIVERY}
Return JSON:
{JSON_SHORT}"""
    for attempt in range(3):
        spec = chat_json(cfg["llm"]["providers"], SYSTEM_STORY, user, temperature=1.0)
        spec["beats"] = _clean_beats(spec.get("beats"), 5)
        n = _words(spec["beats"])
        if lo * 0.8 <= n <= hi * 1.25:
            break
        user += f"\n(Your last draft had {n} words; it MUST be {lo}-{hi}.)"
    spec.update(kind="short_story", seed=seed)
    return _common(spec)


def _check(cfg: dict, script: str, source: str) -> list[str]:
    res = chat_json(cfg["llm"]["providers"], SYSTEM_CHECK, f"""SOURCE (Wikipedia):
{source}

HINDI SCRIPT:
{script}

List every claim in the script that is NOT supported by the SOURCE, is exaggerated, presents a legend as proven
fact, gets a number/date/name wrong, or is disrespectful to real victims. Also flag Hindi spelling mistakes.
Return JSON: {{"problems": ["..."]}} (empty list if the script is accurate).""", temperature=0.2)
    return [str(p) for p in res.get("problems", []) if str(p).strip()]


def _pick_fact_topic(cfg: dict, history: list[dict]) -> dict:
    f = cfg["facts"]
    used = {str(h.get("wiki_title", "")).lower() for h in history if h.get("wiki_title")}
    blocked = {b.lower() for b in f.get("blocked", [])}
    fresh = [t for t in f["topics"] if t.lower() not in used and t.lower() not in blocked]
    random.shuffle(fresh)
    tries = fresh[:4]
    if len(tries) < 4:  # curated list used up: let the LLM suggest more, each must exist on Wikipedia
        sug = chat_json(cfg["llm"]["providers"], SYSTEM_FACT, f"""Suggest 8 English Wikipedia article titles about
haunted places in India or the world, unsolved mysteries, creepy science or dark history that would make a
gripping 50-second Hindi video. Prefer Indian topics. Avoid recent tragedies with identifiable victims.
Already used: {"; ".join(sorted(used))[:3000]}
Return JSON: {{"titles": ["exact Wikipedia title", ...]}}""", temperature=0.9)
        tries += [t for t in sug.get("titles", []) if str(t).lower() not in used | blocked]
    for t in tries:
        try:
            a = wiki.article(t, f.get("wikipedia_lang", "en"))
        except Exception as e:  # noqa: BLE001
            print(f"   ! Wikipedia lookup failed for {t}: {e}")
            continue
        if a and a["title"].lower() not in used:
            return a
    raise RuntimeError("no usable Wikipedia topic found")


def fact_short(cfg: dict, history: list[dict]) -> dict:
    lo, hi = cfg["short"]["words"]
    last_err = None
    for _topic_try in range(3):
        art = _pick_fact_topic(cfg, history)
        print(f"   fact topic: {art['title']} ({art['url']})")
        user = f"""SOURCE (Wikipedia article "{art['title']}"):
{art['text']}

Write a 50-second Hindi "सच" video script about this topic using ONLY facts from the SOURCE above.
Total narration {lo}-{hi} Hindi words in 8-10 beats. Beat 1 is a gripping hook. Make it eerie with atmosphere
and the real details (place, year, what was found / reported), and frame legends as legends. End with a line
that makes people comment.
{DELIVERY}
Return JSON:
{JSON_SHORT}"""
        for attempt in range(3):
            spec = chat_json(cfg["llm"]["providers"], SYSTEM_FACT, user, temperature=0.7)
            try:
                spec["beats"] = _clean_beats(spec.get("beats"), 5)
            except ValueError as e:
                last_err = e
                continue
            script = "\n".join(b["text"] for b in spec["beats"])
            problems = _check(cfg, script, art["text"])
            if not problems:
                spec.update(kind="short_fact", wiki_title=art["title"], source_url=art["url"],
                            source_name=f"Wikipedia: {art['title']}")
                return _common(spec)
            print(f"   fact-check flagged {len(problems)} problem(s): {problems[:3]}")
            last_err = problems
            user += ("\n\nA fact-checker rejected your previous draft:\n- " + "\n- ".join(problems)
                     + "\nRewrite the whole script fixing every point. Previous draft:\n" + script)
        history = history + [{"wiki_title": art["title"]}]  # try a different topic
    raise RuntimeError(f"no fact script passed the fact-check: {last_err}")


# ─── long stories (8–12 min) and the weekly series ─────────────────────────────
JSON_OUTLINE = """{{
  "title": "Hindi title in Devanagari, max 60 characters",
  "thumb_text": "2-4 big Hindi words for the thumbnail",
  "topic": "one-line English summary",
  "characters": [{{"name": "English name", "look": "English: age, face, clothes (max 20 words)"}}],
  "scenes": [{{"title": "short Hindi chapter title", "summary": "English: what happens (2 sentences)"}}],
  "description": "3 Hindi sentences for YouTube (no spoilers)",
  "tags": ["8-10 English or Hinglish search tags"],
  "ambience": "rain | wind | night | static"{extra}
}}"""


def _write_scenes(cfg: dict, outline: dict, system: str, context: str) -> list[dict]:
    per = int(cfg["long"].get("beats_per_scene", 4))
    scenes, done = outline["scenes"], []
    chars = "; ".join(f"{c['name']}: {c.get('look', '')}" for c in outline.get("characters", []))
    i = 0
    while i < len(scenes):
        size = 3
        for attempt in range(4):  # free models sometimes return broken JSON; retry, then go chapter by chapter
            batch = scenes[i:i + size]
            so_far = " ".join(b["text"] for s in done for b in s["beats"])[-1500:]
            try:
                res = chat_json(cfg["llm"]["providers"], system, f"""{context}
Story: "{outline['title']}" — {outline.get('topic', '')}
Characters: {chars}
Full chapter plan: {"; ".join(f"{k + 1}. {s['title']}: {s['summary']}" for k, s in enumerate(scenes))}
The story so far ends with: …{so_far or "(this is the beginning)"}

Now write chapter{"s" if len(batch) > 1 else ""} {i + 1}{f"-{i + len(batch)}" if len(batch) > 1 else ""} in full.
Each chapter has exactly {per} beats; each beat's "text" is
24-30 Hindi words of gripping, atmospheric narration (dialogue inside narration is fine). Keep continuity.
{DELIVERY}
Return JSON: {{"scenes": [{{"title": "...", "beats": [{{"text": "...", "mood": "...", "visual": "..."}}]}}]}}""",
                               temperature=0.9, max_tokens=8000)
                got = res if isinstance(res, list) else (res.get("scenes") or res.get("chapters") or [])
                got = [{"beats": g} if isinstance(g, list) else g for g in got if isinstance(g, (dict, list))]
                new = []
                for k, sc in enumerate(batch):
                    src = got[k] if k < len(got) else {}
                    new.append({"title": str(src.get("title") or sc["title"]),
                                "beats": _clean_beats(src.get("beats"), max(2, per - 2))})
                done += new
                i += len(batch)
                break
            except Exception as e:  # noqa: BLE001
                print(f"   ! chapters {i + 1}+ attempt {attempt + 1}: {type(e).__name__}: {str(e)[:160]}")
                size = 1
        else:
            raise RuntimeError(f"could not write chapter {i + 1} after 4 attempts")
    return done


def long_story(cfg: dict, history: list[dict], series: dict | None = None) -> dict:
    """series=None → standalone story. series={"new": True} starts a series; otherwise it continues
    the series described by the history entry (its plan + earlier parts' summaries)."""
    n = int(cfg["long"].get("scenes", 11))
    parts = int(cfg["schedule"].get("series_parts", 3))
    used = _recent(history, ("long", "short_story"))
    extra, context = "", ""
    if series is None:
        seed = random.choice(STORY_SEEDS)
        ask = f"Plan an ORIGINAL 9-11 minute Hindi horror story (inspiration, use loosely: {seed})."
    elif series.get("new"):
        seed = random.choice(STORY_SEEDS)
        ask = (f"Plan an ORIGINAL {parts}-part Hindi horror SERIES (inspiration: {seed}). Each part is a 9-11 "
               f"minute video. Plan the whole arc now, then outline PART 1 only; Part 1 ends on a cliffhanger.")
        extra = ',\n  "series_title": "Hindi series name (max 40 characters)",\n  "series_plan": "English: the whole ' \
                f'{parts}-part arc, characters, rules of the haunting and the final twist (max 120 words)"'
    else:
        seed = series.get("seed", "")
        part = series["part"]
        ask = (f'Continue the Hindi horror SERIES "{series["series_title"]}". Series plan: {series["series_plan"]}\n'
               f"Earlier parts: {series['so_far']}\nOutline PART {part} of {parts}. "
               + ("It ends on a cliffhanger." if part < parts else "This is the FINAL part: resolve the mystery "
                                                                     "with a chilling final twist."))
        context = f'This is part {part} of {parts} of the series "{series["series_title"]}".'
    outline = chat_json(cfg["llm"]["providers"], SYSTEM_STORY, f"""{ask}
Do NOT repeat these earlier stories: {"; ".join(used[-40:]) or "none"}
Make exactly {n} chapters: a hook in chapter 1, rising dread, at least two scares, and a twist at the end.
Return JSON:
{JSON_OUTLINE.format(extra=extra)}""", temperature=1.0, max_tokens=4000)
    outline["scenes"] = [s for s in outline.get("scenes", []) if isinstance(s, dict) and s.get("title")][:n + 1]
    if len(outline["scenes"]) < n - 2:
        raise ValueError(f"outline has only {len(outline['scenes'])} chapters")
    outline = _common(outline)
    scenes = _write_scenes(cfg, outline, SYSTEM_STORY, context)
    beats = [dict(b, scene=k) for k, s in enumerate(scenes) for b in s["beats"]]
    spec = {**outline, "kind": "long", "seed": seed, "scenes": [s["title"] for s in scenes], "beats": beats}
    if series is not None:
        if series.get("new"):
            spec["series"] = {"id": re.sub(r"\W+", "-", outline.get("topic", "s").lower())[:40],
                              "series_title": str(outline.get("series_title") or outline["title"])[:40],
                              "series_plan": str(outline.get("series_plan") or ""), "part": 1, "parts": parts,
                              "seed": seed}
        else:
            spec["series"] = {k: series[k] for k in ("id", "series_title", "series_plan", "seed")} | \
                             {"part": series["part"], "parts": parts}
        spec["series"]["summary"] = outline.get("topic", "")
        spec["title"] = f"{spec['series']['series_title']} | भाग {spec['series']['part']}"
    print(f"   long story: {len(beats)} beats, {_words(beats)} words")
    return spec


def next_series(history: list[dict], parts: int) -> dict:
    """Continue the latest unfinished series, or start a new one."""
    eps = [h for h in history if h.get("kind") == "long" and h.get("series")]
    if eps:
        last = eps[-1]["series"]
        if last.get("part", parts) < parts:
            same = [e["series"] for e in eps if e["series"].get("id") == last.get("id")]
            return {**last, "part": last["part"] + 1,
                    "so_far": " | ".join(f"Part {s['part']}: {s.get('summary', '')}" for s in same)}
    return {"new": True}
