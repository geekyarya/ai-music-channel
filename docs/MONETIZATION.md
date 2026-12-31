# YouTube Partner Program (YPP) checklist

Source: support.google.com/youtube/answer/72851 and /1311392. Review judges the channel as a whole (theme, most-viewed
and newest videos, titles, thumbnails, descriptions, About section).

## NOTE: this repo is a Hindi horror channel
The repo name says "music", but the code is the Hindi horror pipeline (no music tracks; ambience is synthesized).
`data/history.json` still holds old music entries. If the channel in YouTube Studio is still the music one, the
videos reviewers see do not match this pipeline: decide which one is the channel and keep one clear theme.

## What the code now does for YPP
- AI disclosure: `containsSyntheticMedia: true` on every upload + a visible credits/disclosure line (`disclose_ai: true`).
- Cadence cut to 1 Short/day + 2 long videos/week (was 2/day + 3/week) and a hard cap of 3 uploads/day.
- Every story gets a random creative direction (form, setting, tone, ending) so videos differ in structure.
- Fewer tags and hashtags (no keyword stuffing). Fact Shorts cite their Wikipedia source (CC BY-SA).

## Known remaining risks (code cannot fully fix)
1. Fully automated AI script + AI images + TTS voice is exactly what "inauthentic / mass-produced content" targets.
   Add real human input: edit scripts, add original commentary, vary format, maybe record your own voice.
2. Narration uses Microsoft Edge neural voices via the unofficial edge-tts route: no commercial licence is documented.
   Consider a licensed TTS (Azure Speech, ElevenLabs paid plan, Google Cloud TTS) or your own voice. Keep invoices.
3. Fact Shorts retell Wikipedia: add your own analysis/viewpoint so they are not "reused content".
4. Image models: SDXL (CreativeML OpenRAIL++-M) and FLUX.1-schnell (Apache-2.0) allow commercial use; keep the licence pages.

## Owner's manual checklist (Studio)
- [ ] 1,000 subs + 4,000 public watch hours (12 months) OR 10M Shorts views (90 days); no active strikes.
- [ ] 2-Step Verification on the Google account; AdSense account linked/approved (address PIN verified).
- [ ] Channel > Customization: write an honest About text (what the channel is, that stories are AI-assisted,
      upload schedule), add banner (branding/banner.png), avatar, contact email, links.
- [ ] Studio > Settings > Upload defaults: altered/synthetic content = Yes for realistic content.
- [ ] Remove or unlist older off-theme videos (old music/test uploads), and any near-duplicate videos.
- [ ] Never buy views/subs or ask for engagement tricks.
- [ ] Save screenshots/receipts of tool terms and plan used (TTS, image models, LLMs) in a private folder.
- [ ] If rejected: appeal within 21 days (one chance); or fix and re-apply after 30 days; after a second
      rejection wait 90 days. Fix the channel itself, not just the wording.
