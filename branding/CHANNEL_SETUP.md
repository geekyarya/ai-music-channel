# YouTube channel setup

Do these once, in order. Steps 1–3 happen on YouTube; steps 4–8 connect the
GitHub pipeline so it can upload.

## 1. Create the channel
1. Sign in to <https://www.youtube.com> with the Google account you want to own the channel.
2. Go to <https://www.youtube.com/account> → **Add or manage your channel(s)** → **Create a channel**.
   This makes a *Brand Account* channel with its own name, separate from your personal name.
3. Name: **Neon Ghost Radio** (or your own — then update `channel.name` / `channel.tagline` in `config.yaml` and re-run `python scripts/make_branding.py`).
4. Handle: e.g. `@NeonGhostRadio`.

## 2. Branding (YouTube Studio → Customization → Branding)
- **Picture**: `branding/avatar.png`
- **Banner image**: `branding/banner.png`
- **Video watermark** (optional): `branding/avatar.png`

## 3. Basic info (YouTube Studio → Customization → Basic info)
**Description** (paste):

> रात के अंधेरे में सुनाई जाने वाली हिंदी हॉरर कहानियाँ, और भारत व दुनिया की सच्ची रहस्यमयी घटनाएँ।
> हर दिन 2 Shorts (एक कहानी, एक "सच"), हर सोमवार और बुधवार एक पूरी कहानी, और हर शुक्रवार हमारी हॉरर सीरीज़ का नया भाग।
> सच्ची घटनाओं के स्रोत हर वीडियो के डिस्क्रिप्शन में दिए जाते हैं। कहानियाँ काल्पनिक हैं।
>
> Hindi horror stories • real haunted places • unsolved mysteries • bhoot ki kahaniyan 🔔

(Each upload is flagged to YouTube as altered/synthetic content. With `channel.disclose_ai: true`, the descriptions
also say so in Hindi.)

**Studio → Settings → Channel → Advanced settings**:
- Audience: **No, not made for kids**
- Country: India
- Keywords: `hindi horror story, horror story in hindi, bhoot ki kahani, darawni kahani, haunted places india, real horror, sach, horror series`

**Studio → Settings → Upload defaults**:
- Category: **Entertainment**
- Video language: **Hindi**

## 4. Verify the channel (needed for custom thumbnails)
<https://www.youtube.com/verify> → phone number → SMS code. Without this, the API cannot set thumbnails.

## 5. Google Cloud project + YouTube API
1. <https://console.cloud.google.com/projectcreate> → name it `ai-music-channel` (any name works) → Create.
2. <https://console.cloud.google.com/apis/library/youtube.googleapis.com> → **Enable**.
3. **OAuth consent screen** (<https://console.cloud.google.com/auth/overview>):
   - User type: **External**, app name `AI Music Uploader`, your email for support and developer contact.
   - **Audience** → **Publish app** → status **In production**.
     ⚠️ If it stays in "Testing", the login expires after 7 days and uploads stop.
4. **Clients** (<https://console.cloud.google.com/auth/clients>) → **Create client** → type **Desktop app** → Create → **Download JSON**.

## 6. Get the refresh token (on your own computer)
```bash
pip install google-auth-oauthlib
```
```bash
python scripts/get_youtube_token.py path/to/client_secret_XXXX.json
```
A browser opens. Pick the **channel's** account (choose the Neon Ghost Radio brand account if asked).
On "Google hasn't verified this app", click **Advanced → Go to AI Music Uploader (unsafe)**, then **Allow**. It's your own app.
It prints three values.

## 7. Add the GitHub secrets
<https://github.com/geekyarya/ai-music-channel/settings/secrets/actions/new>, one each:
- `YT_CLIENT_ID`
- `YT_CLIENT_SECRET`
- `YT_REFRESH_TOKEN`

## 8. Request the API audit (so videos can be public)
Until this is approved, API uploads from a new Cloud project are **locked to private**.
Form: <https://support.google.com/youtube/contact/yt_api_form>, choosing "I would like to request an API audit".
Describe it as: *"Personal automation that uploads my own AI-assisted Hindi horror story videos (about 3 a day) to my own channel. Only my own channel; no other users; uses videos.insert and thumbnails.set."*
It usually takes a few days to a few weeks. Uploads keep working meanwhile (as private), and you can review them in Studio.
