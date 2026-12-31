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

CRAFT = """Channel voice (follow closely): the narrator IS the main character and speaks in first person. Open
with his own (varied, original) name and one chilling line of your own about what the story cost him — never
reuse a stock opening, invent a fresh one every time. Ordinary Indian family or village life (दादी, मम्मी, नानी का घर, गाँव, रसोई, कुआँ, पीपल, पुरानी हवेली,
रात की ट्रेन) built around ONE old house/village rule (for example a rule about answering a call at night, counting something, a lamp, a well — invent your own)
that someone breaks. Very short spoken sentences of 3-10 words. Exact times ("रात ठीक 2:40 पर"), small physical
details the listener can feel (बर्फ जैसी ठंडी रोटी, छोटे-छोटे दाँतों के निशान), sound words written out ("टन टन टन",
"ठक", "खट खट"). Plant a clue early and tell the listener (in your own words) to remember it, then pay it off at
the end. After a big reveal, add one plain one-line recap of what it really means. The horror comes
from family secrets, hunger, guilt, broken promises and old debts — never gore. End on a final twist and one
question for the viewer. All characters, places and twists must be your own original creation."""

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


SUBSCRIBE_LINES = [
    "ऐसी ही और डरावनी कहानियों के लिए… चैनल को अभी सब्सक्राइब कर लीजिए।",
    "अगर कहानी ने रोंगटे खड़े किए… तो चैनल को सब्सक्राइब ज़रूर करना।",
    "रोज़ ऐसी कहानियाँ सुननी हैं? तो अभी सब्सक्राइब कर लो… और बेल दबा दो।",
    "ऐसे और राज़ जानने हैं? चैनल को सब्सक्राइब कीजिए… अगली कहानी और डरावनी है।",
]


def add_subscribe(spec: dict) -> dict:
    """Shorts end with a spoken subscribe ask (its own beat, shown with a SUBSCRIBE button on screen)."""
    last = spec["beats"][-1]
    spec["beats"].append({"text": random.choice(SUBSCRIBE_LINES), "visual": last["visual"], "mood": "calm",
                          "cta": True})
    return spec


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


def story_short(cfg: dict, history: list[dict], lore: bool = False) -> dict:
    """lore=True → a folk-belief explainer Short ("Chudail ke pair ulte kyun hote hain?") with a micro story."""
    lo, hi = cfg["short"]["words"]
    used = _recent(history, ("short_story", "long"))
    seeds = [s for s in STORY_SEEDS if s not in " ".join(h.get("seed", "") for h in history[-40:])] or STORY_SEEDS
    seed = random.choice(seeds)
    what = (f"""Write ONE 50-second Hindi folk-belief Short for YouTube Shorts / Instagram Reels about this being or
rule from Indian folk belief: {random.choice(LORE)}. Answer one burning question about it (why/what/how) as BELIEF
("मान्यता है…"), then a tiny first-person story that shows it, ending on a chill.""" if lore else
            f"""Write ONE original Hindi horror micro-story for a 50-second YouTube Short / Instagram Reel, built
around one old rule someone breaks. Inspiration (use loosely): {seed}""")
    user = f"""{what}
Do NOT repeat these earlier stories: {"; ".join(used[-40:]) or "none"}
Total narration {lo}-{hi} Hindi words in 8-10 beats. Beat 1 is a gripping hook (a question or a shocking line).
The last beat is a chilling twist that makes people comment.
{DELIVERY}
Return JSON:
{JSON_SHORT.replace('"description"', '"yt_title": "Hinglish (Latin letters) title with one emoji, max 60 characters, e.g. Jawab Mat Dena 😱 Nanihaal Ka Niyam",\n  "description"')}"""
    for attempt in range(3):
        spec = chat_json(cfg["llm"]["providers"], SYSTEM_STORY, user, temperature=1.0)
        spec["beats"] = _clean_beats(spec.get("beats"), 5)
        n = _words(spec["beats"])
        if lo * 0.8 <= n <= hi * 1.25:
            break
        user += f"\n(Your last draft had {n} words; it MUST be {lo}-{hi}.)"
    spec.update(kind="short_story", seed=seed)
    yt = re.sub(r"\s+", " ", str(spec.get("yt_title") or "")).strip()[:70]
    spec = add_subscribe(_common(spec))
    if yt:
        spec["yt_title"] = yt
    return spec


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
                return add_subscribe(_common(spec))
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


def _write_scenes(cfg: dict, outline: dict, system: str, context: str, fmt: dict | None = None,
                  delivery: str = "") -> list[dict]:
    fmt = fmt or cfg["long"]
    per = int(fmt.get("beats_per_scene", 4))
    wlo, whi = fmt.get("beat_words", [24, 30])
    scenes, done = outline["scenes"], []
    chars = "; ".join(f"{c['name']}: {c.get('look', '')}" for c in outline.get("characters", []))
    i = 0
    while i < len(scenes):
        size = int(fmt.get("chapters_per_call", 3))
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
{wlo}-{whi} Hindi words of gripping, atmospheric narration (dialogue inside narration is fine). Keep continuity.
{delivery or DELIVERY}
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


def long_story(cfg: dict, history: list[dict], series: dict | None = None, fmt: dict | None = None) -> dict:
    """series=None → standalone story. series={"new": True} starts a series; otherwise it continues
    the series described by the history entry (its plan + earlier parts' summaries).
    fmt = cfg["formats"]["series"] → the long multi-part horror series (one named entity, English title)."""
    fmt = fmt or cfg["long"]
    n = int(fmt.get("scenes", 11))
    parts = int(fmt.get("parts", cfg["schedule"].get("series_parts", 3)))
    mins = f'{fmt.get("min_minutes", 9)}-{fmt.get("max_minutes", 11)}'
    used = _recent(history, ("long", "short_story"))
    extra, context = "", ""
    named = bool(fmt.get("named_entity"))
    if series is None:
        seed = random.choice(STORY_SEEDS)
        ask = f"Plan an ORIGINAL {mins} minute Hindi horror story (inspiration, use loosely: {seed})."
    elif series.get("new"):
        seed = random.choice(STORY_SEEDS)
        ask = (f"Plan an ORIGINAL {parts}-part Hindi horror SERIES (inspiration: {seed}). Each part is a {mins} "
               f"minute video. Plan the whole arc now, then outline PART 1 only; Part 1 ends on a cliffhanger.")
        if named:
            ask += (" The series is built around ONE original supernatural entity with a short, haunting name "
                    "(a made-up or rare Hindi/Sanskrit-sounding word, NOT from any film, book, game or real "
                    "religion), with its own rules (how it hunts, what it fears, how it can be stopped).")
            extra = (',\n  "entity": "the entity\'s name in CAPITAL English letters, one word, 4-9 letters"'
                     ',\n  "series_hook": "English: 2-5 word subtitle for the series, e.g. The Night Highway"')
        extra += ',\n  "series_title": "Hindi series name (max 40 characters)",\n  "series_plan": "English: the ' \
                 f'whole {parts}-part arc, characters, rules of the haunting and the final twist (max 150 words)"'
    else:
        seed = series.get("seed", "")
        part = series["part"]
        ask = (f'Continue the Hindi horror SERIES "{series["series_title"]}". Series plan: {series["series_plan"]}\n'
               f"Earlier parts: {series['so_far']}\nOutline PART {part} of {parts} ({mins} minutes). "
               + ("It ends on a cliffhanger." if part < parts else "This is the FINAL part: resolve the mystery "
                                                                     "with a chilling final twist."))
        context = f'This is part {part} of {parts} of the series "{series["series_title"]}".'
        if part > 1:
            context += " Chapter 1 opens with a short, gripping recap of what happened so far (2-3 beats)."
    if fmt.get("hinglish"):
        extra += (',\n  "yt_title": "YouTube title in Hinglish (Hindi words in LATIN letters), max 70 characters, built '
                  'around the rule, e.g. \'Panchvi Roti Mat Khana: Dadi Ka Purana Niyam\' or \'Raat 2:10 Baje Train '
                  'Mein Ginti Mat Karna\'"'
                  ',\n  "yt_description": "2-3 sentences in Hinglish (Latin letters): a hook question and what the '
                  'listener will find out, no spoilers; never call it true, real or sachhi (it is fiction)"'
                  ',\n  "thumb_words": "2-3 Hinglish words in CAPITALS (Latin letters) for the thumbnail, e.g. 5VI ROTI? '
                  'or KOI PEECHHE HAI..."'
                  ',\n  "thumb_side": "optional 2-4 Hinglish words in CAPITALS for the top-right corner, e.g. RAAT 2:40 '
                  'BAJE or FULL STORY (empty string if not needed)"'
                  ',\n  "thumb_scene": "English: ONE striking thumbnail picture: the frightened main character (name, '
                  'look) on one side and the entity or the cursed object clearly visible on the other (max 40 words)"')
    if named:
        extra += (',\n  "thumb_words": "2-4 English words in CAPITALS for the thumbnail (the scariest idea of this '
                  'part, e.g. IT CAME BACK)"'
                  ',\n  "thumb_scene": "English: ONE striking thumbnail picture for this part: a close-up of a '
                  'terrified character\'s face (name them, give the look) filling one side, and the entity or '
                  'threat clearly visible behind them on the other side; strong light on the face (max 40 words)"')
    outline = chat_json(cfg["llm"]["providers"], SYSTEM_STORY, f"""{ask}
Do NOT repeat these earlier stories: {"; ".join(used[-40:]) or "none"}
Make exactly {n} chapters: a hook in chapter 1, rising dread, scares spread through the whole video, a
mini-cliffhanger at the end of every chapter, and a twist at the end.
Return JSON:
{JSON_OUTLINE.format(extra=extra)}""", temperature=1.0, max_tokens=6000)
    outline["scenes"] = [s for s in outline.get("scenes", []) if isinstance(s, dict) and s.get("title")][:n + 1]
    if len(outline["scenes"]) < n - 2:
        raise ValueError(f"outline has only {len(outline['scenes'])} chapters")
    outline = _common(outline)
    scenes = _write_scenes(cfg, outline, SYSTEM_STORY, context, fmt)
    beats = [dict(b, scene=k) for k, s in enumerate(scenes) for b in s["beats"]]
    spec = {**outline, "kind": "long", "format": fmt.get("name") or ("series" if named else "story"), "seed": seed,
            "thumb_scene": str(outline.get("thumb_scene") or "")[:300],
            "scenes": [s["title"] for s in scenes], "beats": beats}
    if series is not None:
        if series.get("new"):
            ent = re.sub(r"[^A-Z]", "", str(outline.get("entity") or "").upper())[:12]
            spec["series"] = {"id": re.sub(r"\W+", "-", outline.get("topic", "s").lower())[:40],
                              "series_title": str(outline.get("series_title") or outline["title"])[:40],
                              "series_plan": str(outline.get("series_plan") or ""), "part": 1, "parts": parts,
                              "seed": seed}
            if named and ent:
                spec["series"].update(entity=ent, hook=str(outline.get("series_hook") or "")[:40])
        else:
            spec["series"] = {k: series[k] for k in ("id", "series_title", "series_plan", "seed", "entity", "hook")
                              if k in series} | {"part": series["part"], "parts": parts}
        spec["series"]["summary"] = outline.get("topic", "")
        sr = spec["series"]
        if sr.get("entity"):  # Eiko-style: "KARAAL Part 2 - Hindi Horror Story | The Night Highway"
            spec["title"] = (f"{sr['entity']} Part {sr['part']} - Hindi Horror Story"
                             + (f" | {sr['hook']}" if sr.get("hook") else ""))[:100]
            spec["thumb_label"] = f"HINDI HORROR STORY • PART {sr['part']}"
            spec["thumb_big"] = sr["entity"]
            spec["thumb_words"] = re.sub(r"[^A-Za-z0-9 !?'@]", "", str(outline.get("thumb_words") or "")).upper()[:28]
        else:
            spec["title"] = f"{sr['series_title']} | भाग {sr['part']}"
    if fmt.get("hinglish"):
        _hinglish_meta(spec, outline)
    print(f"   long story: {len(beats)} beats, {_words(beats)} words")
    return spec


def _latin(x, n: int) -> str:
    return re.sub(r"\s+", " ", re.sub(r"[^\x20-\x7E]", "", str(x or ""))).strip()[:n]


def _hinglish_meta(spec: dict, src: dict) -> None:
    """Hinglish (Latin-letter) YouTube title/description + thumbnail words, like the channel we follow."""
    t = _latin(src.get("yt_title"), 90).strip(" |:-")
    if t:
        spec["title"] = t
    if src.get("yt_description"):
        d = str(src["yt_description"]).strip()
        # it is fiction: never claim it is a true story
        d = re.sub(r"\b(sachh?i|sachchi|asli|real|true)\s+(aur\s+)?", "", d, flags=re.I)
        spec["description"] = re.sub(r"  +", " ", d)
    spec["thumb_words"] = _latin(src.get("thumb_words"), 24).upper()
    spec["thumb_side"] = _latin(src.get("thumb_side"), 22).upper()
    spec["thumb_scene"] = str(src.get("thumb_scene") or spec.get("thumb_scene") or "")[:300]
    spec["thumb_style"] = "rkk"


# ─── "4 Forms" folklore explainer episodes: 4 levels, each a belief + a short first-person story ─────────
LORE = ["bhoot", "pret", "pishach", "chudail", "daayan", "mohini", "yakshini", "jinn", "brahmarakshas", "vetal",
        "munjya", "shakchunni", "nishi", "kichkandi", "chetki", "dakini", "kalpurush", "jalpari (Indian folk)",
        "bhoot-bangla spirits", "aleya (marsh lights)", "petni", "skandakata", "mamdo", "gayal", "jokhini"]


def levels_episode(cfg: dict, history: list[dict]) -> dict:
    fmt = cfg["formats"]["levels"]
    used = [h.get("topic", "") for h in history if h.get("format") == "levels"][-20:]
    per = int(fmt.get("story_beats", 8))
    wlo, whi = fmt.get("beat_words", [38, 46])
    plan = chat_json(cfg["llm"]["providers"], SYSTEM_STORY, f"""Plan one 9-11 minute Hindi "4 levels" folklore
episode: four related beings, places or curses from Indian (or Indian-subcontinent) folk belief, ordered from
level 1 (least dangerous) to level 4 (most dangerous), with ONE clear rule that separates them (e.g. what they are
bound to, how they hunt, how you can escape). Folk beliefs, not facts: say "मान्यता है", "कहा जाता है".
Candidates: {", ".join(LORE)}. Do not repeat these earlier episodes: {"; ".join(used) or "none"}
Return JSON: {{"topic": "English one-line summary", "yt_title": "English YouTube title, max 90 characters, like
'4 Shadows of the Night: The Real Difference Between Ghosts, Spirits, Vampires and Jinns' (your own wording)",
"yt_description": "4-6 lines in Hinglish (Latin letters): a hook, then 'Level 1: NAME — ...' for each level, then
'Which level scared you most? Comment 1, 2, 3 or 4.'", "thumb_words": "2-3 CAPITAL words, e.g. BHOOT VS JINN",
"thumb_scene": "English: one striking picture of two of the beings facing each other in a dark Indian night (max
40 words)", "rule": "English: the one rule that separates the 4 levels", "characters": [{{"name": "English name",
"look": "English look, max 20 words"}}], "levels": [{{"name": "Hindi name in Devanagari", "latin": "LATIN NAME",
"idea": "English: the belief, and the original mini-story told in first person (2 sentences)"}}], "tags": ["10
search tags"]}}""", temperature=1.0, max_tokens=3000)
    levels = [x for x in plan.get("levels", []) if isinstance(x, dict) and x.get("name")][:4]
    if len(levels) < 4:
        raise ValueError("levels plan has fewer than 4 levels")
    scenes, beats = [], []
    for k, lv in enumerate(levels):
        first, last = k == 0, k == 3
        res = chat_json(cfg["llm"]["providers"], SYSTEM_STORY, f"""Episode: "{plan.get('yt_title', '')}". Rule that
separates the levels: {plan.get('rule', '')}. Levels: {"; ".join(f"{i + 1}. {x['name']}" for i, x in enumerate(levels))}
Characters: {"; ".join(f"{c.get('name')}: {c.get('look', '')}" for c in plan.get("characters", []) if isinstance(c, dict))}
Write LEVEL {k + 1}: {lv['name']} — {lv.get('idea', '')}
{"Begin with 2 beats of channel intro: a hook question about all four, and 'हर लेवल पिछले से ज़्यादा खतरनाक है… आखिर तक देखना।'" if first else ""}
Then {"" if first else "begin with 'लेवल " + str(k + 1) + "…' and "}2 beats explaining the belief (framed as belief), then
{per} beats of a short, original first-person story that shows it (a rule, an exact time, a sound, a twist).
{"End with 2 beats: which level scared you most — comment the level number — and that the next episode is coming." if last else "End on a line that pulls into the next, more dangerous level."}
Every beat's "text" is {wlo}-{whi} Hindi words.
{DELIVERY}
Return JSON: {{"title": "short Hindi chapter title", "beats": [{{"text": "...", "mood": "...", "visual": "..."}}]}}""",
                         temperature=0.9, max_tokens=7000)
        bs = _clean_beats((res if isinstance(res, dict) else {}).get("beats"), per)
        scenes.append(f"Level {k + 1}: " + str(lv.get("latin") or lv["name"]).title())
        beats += [dict(b, scene=k) for b in bs]
    spec = _common({"title": plan.get("yt_title", ""), "topic": plan.get("topic", ""), "tags": plan.get("tags", []),
                    "description": plan.get("yt_description", ""), "ambience": "night",
                    "characters": plan.get("characters", [])})
    spec.update(kind="long", format="levels", beats=beats, scenes=scenes, seed=plan.get("rule", ""))
    _hinglish_meta(spec, plan)
    spec["title"] = _latin(plan.get("yt_title"), 100) or spec["title"]
    print(f"   levels episode: {len(beats)} beats, {_words(beats)} words")
    return spec


# ─── Sleep Specials: 45-55 min calm narration of real mysteries (Wikipedia-grounded) ───────────────────
SYSTEM_SLEEP = ("You write 'Sleep Special' episodes for a Hindi mystery channel: long, calm, soothing narration that "
                "people listen to at bedtime — fascinating real mysteries, eerie places and strange history, told "
                "slowly and gently like a warm late-night radio host talking to one friend. You ONLY use facts "
                "stated in the SOURCE text you are given; legends are framed as legends ('कहा जाता है'), never as "
                "proven. No jump-scares, no shouting, no cliffhanger panic. Reply with JSON only.\n" + RULES)

SLEEP_DELIVERY = """Delivery: slow, soft and soothing, never dramatic. Long flowing sentences are fine. Paint calm,
vivid pictures (the sound of waves, the dust of an old fort, the cold night sky). Use "..." for gentle pauses.
Do not add a "mood" field."""


def _sleep_plan(cfg: dict, history: list[dict], k: int) -> dict:
    f = cfg["facts"]
    used = {str(t).lower() for h in history for t in (h.get("wiki_titles") or [h.get("wiki_title", "")]) if t}
    blocked = {b.lower() for b in f.get("blocked", [])}
    themes = [h.get("theme", "") for h in history if h.get("format") == "sleep"][-12:]
    pool = [t for t in f["topics"] if t.lower() not in used | blocked]
    random.shuffle(pool)
    plan = chat_json(cfg["llm"]["providers"], SYSTEM_SLEEP, f"""Plan one 50-minute Hindi "Sleep Special" episode.
Choose ONE theme (examples: the ocean's deepest mysteries; forts and palaces where time stopped; strange sounds
nobody can explain; ships and lighthouses that went silent; mysteries of the night sky; abandoned cities).
Recent themes (do not repeat): {"; ".join(themes) or "none"}
Pick {k + 3} real topics for the theme, each an EXACT English Wikipedia article title with a long article.
Ideas you may use: {"; ".join(pool[:30])}
Never use: {"; ".join(sorted(used | blocked))[:2500] or "none"}
Return JSON: {{"theme": "English theme", "title": "English YouTube title ending with (Sleep Special), max 70
characters, e.g. Ocean's Deepest Secrets Revealed (Sleep Special)", "thumb_words": "2-4 English words in CAPITALS",
"description": "3 calm Hindi sentences for YouTube", "tags": ["10 English/Hinglish search tags"],
"thumb_scene": "English: ONE striking thumbnail picture: an awe-struck explorer's face (Indian, lit by a lantern
or torch) filling one side, and the most mysterious place or object of the episode glowing behind on the other
side (max 40 words)",
"topics": ["exact Wikipedia title", ...]}}""", temperature=0.9, max_tokens=3000)
    arts = []
    for t in plan.get("topics", []):
        if len(arts) == k:
            break
        try:
            a = wiki.article(str(t), f.get("wikipedia_lang", "en"))
        except Exception as e:  # noqa: BLE001
            print(f"   ! Wikipedia lookup failed for {t}: {e}")
            continue
        if a and len(a["text"]) >= 2500 and a["title"].lower() not in used | blocked \
                and a["title"] not in [x["title"] for x in arts]:
            arts.append(a)
    plan["articles"] = arts
    return plan


def sleep_special(cfg: dict, history: list[dict]) -> dict:
    fmt = cfg["formats"]["sleep"]
    k = int(fmt.get("segments", 5))
    for _ in range(3):
        plan = _sleep_plan(cfg, history, k)
        if len(plan["articles"]) >= max(3, k - 1):
            break
        print(f"   ! only {len(plan['articles'])} usable Wikipedia topics; planning again")
    else:
        raise RuntimeError("could not find enough Wikipedia topics for a Sleep Special")
    arts = plan["articles"]
    print("   sleep special: " + plan.get("theme", "") + " — " + "; ".join(a["title"] for a in arts))
    per_seg = int(fmt.get("chapters_per_segment", 6))
    scenes_all, beats, sources = [], [], []
    for si, a in enumerate(arts):
        first, last = si == 0, si == len(arts) - 1
        outline = chat_json(cfg["llm"]["providers"], SYSTEM_SLEEP, f"""SOURCE (Wikipedia "{a['title']}"):
{a['text'][:9000]}

This is part {si + 1} of {len(arts)} of the Sleep Special "{plan.get('title', '')}" (theme: {plan.get('theme', '')}).
Plan this part as exactly {per_seg} chapters that walk calmly through the SOURCE: the place/setting, the history,
the strange events, what people reported, what is known and what is still unknown.
{"Chapter 1 begins with a warm welcome: tell the listener to get comfortable, dim the lights and relax." if first else
 "Chapter 1 begins with a gentle transition from the previous story."}
{"The last chapter ends the episode with a soft good-night and asks which mystery they liked most." if last else ""}
Return JSON: {{"segment_title": "short Hindi title of this mystery", "characters": [],
"scenes": [{{"title": "short Hindi chapter title", "summary": "English: which facts from the SOURCE it covers"}}]}}""",
                            temperature=0.7, max_tokens=3000)
        outline["scenes"] = [s for s in outline.get("scenes", []) if isinstance(s, dict) and s.get("title")][:per_seg]
        if len(outline["scenes"]) < 3:
            print(f"   ! skipped {a['title']}: outline too thin")
            continue
        outline.update(title=plan.get("title", ""), topic=a["title"])
        ctx = (f"SOURCE (Wikipedia \"{a['title']}\"), use ONLY these facts:\n{a['text'][:9000]}\n\n"
               "Write calm, soothing Sleep Special narration.")
        ok = None
        for attempt in range(3):
            scenes = _write_scenes(cfg, outline, SYSTEM_SLEEP, ctx, fmt, SLEEP_DELIVERY)
            script = "\n".join(b["text"] for sc in scenes for b in sc["beats"])
            problems = _check(cfg, script, a["text"][:9000])
            if not problems:
                ok = scenes
                break
            print(f"   fact-check ({a['title']}) flagged {len(problems)}: {problems[:2]}")
            ctx += ("\n\nA fact-checker rejected the previous draft for: " + " | ".join(problems[:8])
                    + "\nAvoid all of these.")
        if not ok:
            print(f"   ! dropped {a['title']}: did not pass the fact-check")
            continue
        for sc in ok:
            n = len(scenes_all)
            scenes_all.append(sc["title"] if sc is not ok[0] else str(outline.get("segment_title") or sc["title"]))
            beats += [dict(b, scene=n, mood="sleep") for b in sc["beats"]]
        sources.append(a)
    if len(sources) < 3:
        raise RuntimeError(f"only {len(sources)} Sleep Special parts passed the fact-check")
    spec = _common({"title": plan.get("title", ""), "thumb_text": plan.get("thumb_words", ""),
                    "topic": plan.get("theme", ""), "description": plan.get("description", ""),
                    "tags": plan.get("tags", []), "ambience": "rain", "characters": []})
    title = re.sub(r"\s*\(?sleep special\)?\s*$", "", plan.get("title", ""), flags=re.I).strip()[:75]
    spec.update(kind="long", format="sleep", theme=plan.get("theme", ""), beats=beats, scenes=scenes_all,
                title=f"{title} (Sleep Special)", wiki_titles=[a["title"] for a in sources],
                sources=[{"title": a["title"], "url": a["url"]} for a in sources],
                thumb_label="SLEEP SPECIAL • हिंदी", thumb_scene=str(plan.get("thumb_scene") or "")[:300],
                thumb_words=re.sub(r"[^A-Za-z0-9 !?']", "", str(plan.get("thumb_words") or title)).upper()[:28])
    print(f"   sleep special: {len(beats)} beats, {_words(beats)} words, {len(sources)} mysteries")
    return spec


def next_series(history: list[dict], parts: int, named: bool = False) -> dict:
    """Continue the latest unfinished series, or start a new one. named=True only continues Eiko-style
    series (ones with a named entity)."""
    eps = [h for h in history if h.get("kind") == "long" and h.get("series")
           and (not named or h["series"].get("entity"))]
    if eps:
        last = eps[-1]["series"]
        if last.get("part", parts) < last.get("parts", parts):
            same = [e["series"] for e in eps if e["series"].get("id") == last.get("id")]
            return {**last, "part": last["part"] + 1,
                    "so_far": " | ".join(f"Part {s['part']}: {s.get('summary', '')}" for s in same)}
    return {"new": True}
