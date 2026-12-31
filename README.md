# 👻 Neon Ghost Radio: fully automated Hindi horror channel, 100% free

GitHub Actions makes and posts everything:

| What | When (IST) | Format |
|---|---|---|
| **Short / Reel** — alternates a *horror story* and a *real horror fact* ("सच") | every day, ~21:45 | 45–60 s, 1080×1920, YouTube Short + Instagram Reel + Facebook Reel |
| **Long story** | Wed, ~15:30 | 8–12 min, 1920×1080, YouTube, with thumbnail and chapters |
| **Weekly series** — "भाग 1 → 2 → 3", one part per week | Fri, ~15:30 | same as the long story; ends on a cliffhanger until the final part |

Each video:
1. **Script (Hindi, Devanagari)** from a free LLM chain (Gemini free tier → Groq → GitHub Models). Stories are
   original; nothing repeats (`data/history.json` keeps every topic). Rules baked into every prompt: no gore,
   no mocking real victims, no religion/caste bashing, legends framed as legends.
2. **Facts are grounded in Wikipedia.** A "सच" Short is written *only* from the text of a Wikipedia article
   (free MediaWiki API), then a second LLM pass fact-checks the script against that text; anything unsupported
   is rewritten or the topic is dropped. The article link goes in the description, and the article name is shown on screen.
3. **Narration** with free Microsoft Edge neural voices (`hi-IN-MadhurNeural` / `hi-IN-SwaraNeural`), at 1.5× speed
   with no pitch or echo effects, so they sound like a real storyteller. **Ambience is synthesized** (rain + thunder, wind, night crickets, radio
   static, a low drone, low "booms" on scene changes). No music tracks.
4. **One dark cinematic picture per beat**: SDXL on the free Kaggle GPU; if Kaggle is busy, FLUX.1-schnell on
   a free Hugging Face Space; if that fails too, moody fog/moon/silhouette art drawn on the runner.
5. **Video**: slow zoom/pan per picture, dips to black, flicker, film grain, vignette, cold colour grade.
6. **Devanagari subtitles** timed word-by-word with **faster-whisper**, drawn with Noto Sans Devanagari through
   Pillow + raqm (correct Hindi shaping; libass misplaces the ि matra).
7. **Thumbnail** with big Hindi text (long videos; "भाग N" badge for the series).
8. **Upload** to YouTube (Hindi, category Entertainment, `containsSyntheticMedia: true`), and for Shorts also
   to the Instagram account and Facebook Page named in `config.yaml` — never any other account the token can reach.

| Piece | Free service | Cost |
|---|---|---|
| Scripts + fact-check | Gemini free tier (`GEMINI_API_KEY`), Groq (`GROQ_API_KEY`), GitHub Models | $0 |
| Fact sources | Wikipedia API | $0 |
| Voice | Edge neural TTS (espeak-ng as an emergency fallback) | $0 |
| Pictures | SDXL on Kaggle (≈30 GPU-h/week), FLUX Space on Hugging Face (`HF_TOKEN`), procedural | $0 |
| Subtitle timing | faster-whisper on the runner CPU | $0 |
| Video | ffmpeg + numpy + Pillow on the runner | $0 |
| Scheduling | GitHub Actions (public repo: unlimited minutes) | $0 |
| Upload | YouTube Data API, Instagram Graph API, Facebook Page Reels API | $0 |

Kaggle budget: a Short uses ~10 GPU-minutes, a long video ~25 → about 4 GPU-hours a week of the free 30.

---

## Setup
Secrets (repo → Settings → Secrets and variables → Actions) — the existing ones are reused unchanged:
`GEMINI_API_KEY`, `GROQ_API_KEY`, `KAGGLE_USERNAME`, `KAGGLE_KEY`, `HF_TOKEN`, `YT_CLIENT_ID`,
`YT_CLIENT_SECRET`, `YT_REFRESH_TOKEN`, `IG_ACCESS_TOKEN` (+ optional `IG_USER_ID`).
Channel, Instagram and Facebook setup: [branding/CHANNEL_SETUP.md](branding/CHANNEL_SETUP.md) and
[branding/INSTAGRAM_SETUP.md](branding/INSTAGRAM_SETUP.md).

## Test (dry run)
**Actions → Hindi horror → Run workflow**, choose `short` or `long`, leave **Upload** unticked.
Everything is made and nothing is posted; download the `horror-N` artifact (video, thumbnail, script, pictures).
Dry runs never write to `data/history.json`.

## Customize (`config.yaml`)
- `channel`: name, Hindi tagline, `disclose_ai` (adds a visible AI line to descriptions; the YouTube
  synthetic-content flag is always on)
- `schedule`: slots, long-video days, series day and number of parts (keep the `cron:` lines in
  `.github/workflows/horror.yml` in step)
- `short` / `long`: lengths and sizes · `voices`: voices, speed, pitch
- `images`: engine order, style and negative prompt · `facts.topics`: curated Wikipedia topics, `facts.blocked`
- `youtube` / `instagram` / `facebook`: tags, hashtags, comment prompt, which account/Page is allowed

## Run locally
```bash
sudo apt-get install -y ffmpeg fonts-noto-core espeak-ng libraqm0
```
```bash
pip install -r requirements.txt
```
```bash
python src/main.py --kind short --offline --no-upload --images procedural
```
`--offline` uses a built-in sample script (no LLM key). Output: `out/<date>-<topic>/` with `video.mp4`,
`thumbnail.jpg`, `script.json`, `metadata.json`, `images/`.
Regenerate channel art: `python scripts/make_branding.py`.

## Layout
```
src/main.py         orchestrator (slots, skip guards, uploads, history)
src/writer.py       Hindi scripts: story Shorts, fact Shorts, long stories, series
src/wiki.py         Wikipedia grounding
src/llm.py          free LLM provider chain
src/voice.py        Edge TTS narration, eerie voice, synthesized ambience, mix
src/visuals.py      pictures: Kaggle SDXL → HF FLUX Space → procedural
src/sdxl_kernel.py  the script that runs on Kaggle
src/subs.py         faster-whisper timing + Devanagari caption overlays
src/render.py       ffmpeg assembly + thumbnail
src/youtube.py, src/instagram.py, src/facebook.py   uploaders
```

## Good to know
- **AI disclosure:** every YouTube upload sets `containsSyntheticMedia: true`. Keep it on.
- **Monetization:** YouTube may refuse monetization for templated, mass-produced AI uploads. Varied stories,
  the fact series with sources, and recurring series help.
- **Safety:** fiction is labelled as fiction in every description; facts carry their source link.
- GitHub pauses schedules on repos with no activity for 60 days; the history commit after each upload prevents that.
- The old music and Captain Gamchha pipelines were removed in the horror pivot; they are in the git history
  if ever needed.

- **Monetization (YPP) checklist and risks:** see [docs/MONETIZATION.md](docs/MONETIZATION.md).
