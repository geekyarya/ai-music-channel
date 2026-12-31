"""Make low-value old videos PRIVATE (reversible: nothing is deleted). Dry run unless APPLY=true.
Rules: public, older than MIN_AGE_DAYS, views <= MAX_VIEWS, or (Neon Ghost) leftover music-era uploads."""
import json, os, re, sys, datetime as dt
sys.path.insert(0, os.path.dirname(__file__))
from channel_audit_lib import creds
from googleapiclient.discovery import build

APPLY = os.environ.get("APPLY", "").lower() == "true"
MIN_AGE = int(os.environ.get("MIN_AGE_DAYS", "14")); MAX_VIEWS = int(os.environ.get("MAX_VIEWS", "10"))
MUSIC = re.compile(r"\|\s*NGR\s*\(|🎧|Hindi Song\)|\(.*Song\)") if os.environ.get("TIDY_MUSIC", "").lower() == "true" else None
yt = build("youtube", "v3", credentials=creds())
pl = yt.channels().list(part="contentDetails", mine=True).execute()["items"][0]["contentDetails"]["relatedPlaylists"]["uploads"]
ids, tok = [], None
while True:
    r = yt.playlistItems().list(part="contentDetails", playlistId=pl, maxResults=50, pageToken=tok).execute()
    ids += [i["contentDetails"]["videoId"] for i in r["items"]]; tok = r.get("nextPageToken")
    if not tok: break
now = dt.datetime.now(dt.timezone.utc); pick = []
for i in range(0, len(ids), 50):
    for v in yt.videos().list(part="snippet,statistics,status", id=",".join(ids[i:i + 50])).execute()["items"]:
        if v["status"]["privacyStatus"] != "public": continue
        age = (now - dt.datetime.fromisoformat(v["snippet"]["publishedAt"].replace("Z", "+00:00"))).days
        views = int(v["statistics"].get("viewCount", 0)); t = v["snippet"]["title"]
        if (MUSIC and MUSIC.search(t)) or (age >= MIN_AGE and views <= MAX_VIEWS):
            pick.append((v, age, views))
print(f"{len(pick)} of {len(ids)} videos would be made private" + ("" if APPLY else " (DRY RUN, nothing changed)"))
for v, age, views in pick[:200]:
    print(f"  {views:>4}v {age:>3}d {v['snippet']['title'][:80]}")
if APPLY:
    done = 0
    for v, _, _ in pick:
        st = v["status"]; st["privacyStatus"] = "private"; st.pop("publishAt", None)
        try:
            yt.videos().update(part="status", body={"id": v["id"], "status": st}).execute(); done += 1
        except Exception as e:
            print("update failed:", str(e)[:200]); break
    print("made private:", done)
