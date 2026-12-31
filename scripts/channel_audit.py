"""Read-only YouTube channel audit for monetisation review risks. Prints a report; changes nothing; prints no secrets."""
import json, os, re, sys, collections, datetime as dt, statistics
from google.oauth2.credentials import Credentials
from googleapiclient.discovery import build

def creds():
    t = os.environ.get("YT_TOKEN", "").strip()
    if t:
        d = json.loads(t)
        cid, sec, ref, uri = d["client_id"], d["client_secret"], d["refresh_token"], d.get("token_uri", "https://oauth2.googleapis.com/token")
    else:
        g = lambda *ks: next((os.environ[k].strip().strip("\"'") for k in ks if os.environ.get(k)), "")
        cid, sec, ref = g("YOUTUBE_CLIENT_ID", "YT_CLIENT_ID"), g("YOUTUBE_CLIENT_SECRET", "YT_CLIENT_SECRET"), g("YOUTUBE_REFRESH_TOKEN", "YT_REFRESH_TOKEN")
        uri = "https://oauth2.googleapis.com/token"
    return Credentials(None, refresh_token=ref, token_uri=uri, client_id=cid, client_secret=sec)

def dur(s):
    m = re.fullmatch(r"PT(?:(\d+)H)?(?:(\d+)M)?(?:(\d+)S)?", s or "")
    h, mi, se = (int(x or 0) for x in m.groups()) if m else (0, 0, 0)
    return h * 3600 + mi * 60 + se

def toks(t): return {w.lower() for w in re.findall(r"[\w\u0900-\u097F]{3,}", t or "")}

yt = build("youtube", "v3", credentials=creds())
try:
    ch = yt.channels().list(part="snippet,statistics,contentDetails,status,brandingSettings", mine=True).execute()["items"][0]
except Exception as e:
    print("Could not read the channel with this token:", str(e)[:300]); sys.exit(0)
sn, st = ch["snippet"], ch["statistics"]
print(f"CHANNEL: {sn['title']} | created {sn['publishedAt'][:10]} | country {sn.get('country','(not set)')}")
print(f"subs {st.get('subscriberCount','hidden')} | videos {st.get('videoCount')} | views {st.get('viewCount')}")
print("About text:", "SET" if (sn.get("description") or "").strip() else "EMPTY", f"({len(sn.get('description') or '')} chars)")
print("Banner:", "set" if ch.get("brandingSettings", {}).get("image", {}).get("bannerExternalUrl") else "NOT SET",
      "| contact keywords:", ch.get("brandingSettings", {}).get("channel", {}).get("keywords", "")[:80] or "none")
print("madeForKids default:", ch.get("status", {}).get("madeForKids"), "| longUploadsStatus:", ch.get("status", {}).get("longUploadsStatus"))
pl = ch["contentDetails"]["relatedPlaylists"]["uploads"]
ids, tok = [], None
while len(ids) < 300:
    r = yt.playlistItems().list(part="contentDetails", playlistId=pl, maxResults=50, pageToken=tok).execute()
    ids += [i["contentDetails"]["videoId"] for i in r["items"]]
    tok = r.get("nextPageToken")
    if not tok: break
vids = []
for i in range(0, len(ids), 50):
    vids += yt.videos().list(part="snippet,contentDetails,statistics,status", id=",".join(ids[i:i + 50])).execute()["items"]
print(f"\nVIDEOS READ: {len(vids)}")
rows = []
for v in vids:
    s, c, x, u = v["snippet"], v["contentDetails"], v.get("statistics", {}), v["status"]
    d = dur(c["duration"])
    rows.append(dict(id=v["id"], title=s["title"], at=s["publishedAt"], dur=d, short=d <= 180, views=int(x.get("viewCount", 0)),
                     likes=int(x.get("likeCount", 0)), comments=int(x.get("commentCount", 0)), priv=u["privacyStatus"],
                     kids=u.get("madeForKids"), synth=u.get("containsSyntheticMedia"), desc=s.get("description", ""),
                     tags=s.get("tags", []), cat=s.get("categoryId"), lang=s.get("defaultAudioLanguage")))
pub = [r for r in rows if r["priv"] == "public"]
print("privacy:", dict(collections.Counter(r["priv"] for r in rows)))
sh, lg = [r for r in pub if r["short"]], [r for r in pub if not r["short"]]
print(f"public Shorts/short clips {len(sh)} | long {len(lg)}")
for name, grp in (("Shorts", sh), ("Long", lg)):
    if grp:
        vs = [r["views"] for r in grp]
        print(f"  {name}: total views {sum(vs)}, median {statistics.median(vs):.0f}, max {max(vs)}, zero-view videos {sum(1 for v in vs if v == 0)}")
days = collections.Counter(r["at"][:10] for r in pub)
print("uploads/day: max", max(days.values()) if days else 0, "| avg", f"{len(pub)/max(1,len(days)):.1f}", "| active days", len(days))
last = sorted(pub, key=lambda r: r["at"], reverse=True)[:30]
print("\nLAST 30 PUBLIC TITLES:")
for r in last:
    print(f"  {r['at'][:10]} {'S' if r['short'] else 'L'} {r['views']:>6}v  {r['title'][:90]}")
# repetition: opening 2 words, pairwise title similarity
op = collections.Counter(" ".join(r["title"].split()[:2]).lower() for r in pub)
print("\nmost repeated 2-word title openers:", op.most_common(5))
sims = 0; pairs = 0
tt = [toks(r["title"]) for r in last]
for a in range(len(tt)):
    for b in range(a + 1, len(tt)):
        pairs += 1
        if tt[a] and tt[b] and len(tt[a] & tt[b]) / len(tt[a] | tt[b]) > 0.6: sims += 1
print(f"near-duplicate title pairs among last 30: {sims}/{pairs}")
emoji = sum(1 for r in pub if re.search(r"[\U0001F300-\U0001FAFF\u2600-\u27BF]", r["title"]))
caps = sum(1 for r in pub if sum(c.isupper() for c in r["title"]) > 0.5 * len(r["title"]))
click = sum(1 for r in pub if re.search(r"(?i)(shocking|you won'?t believe|exposed|100%|mystery solved|सच जान|चौंक|हैरान|😱)", r["title"]))
print(f"titles with emoji: {emoji}, mostly capitals: {caps}, clickbait words: {click}  (of {len(pub)})")
tag_counts = [len(r["tags"]) for r in pub]
print("avg tags/video:", f"{statistics.mean(tag_counts):.1f}" if tag_counts else 0, "| max", max(tag_counts or [0]))
nodesc = sum(1 for r in pub if len(r["desc"].strip()) < 100)
print("public videos with a short/empty description:", nodesc)
print("synthetic-media flag set on:", sum(1 for r in pub if r["synth"]), "of", len(pub))
print("madeForKids videos:", sum(1 for r in pub if r["kids"]))
descs = collections.Counter(r["desc"].strip()[:120] for r in pub)
print("identical first 120 chars of description (template risk):", descs.most_common(1)[0][1] if descs else 0, "videos share the top one")
low = [r for r in pub if r["views"] <= 20 and (dt.datetime.now(dt.timezone.utc) - dt.datetime.fromisoformat(r["at"].replace("Z", "+00:00"))).days > 14]
print("older than 14 days with <=20 views:", len(low), "of", len(pub))
print("\nTOP 8 BY VIEWS (reviewers look at these):")
for r in sorted(pub, key=lambda r: -r["views"])[:8]:
    print(f"  {r['views']:>7}v {'S' if r['short'] else 'L'} {r['title'][:80]}")
print("\nWORST 8 OLD VIDEOS (candidates to unlist):")
for r in sorted(low, key=lambda r: r["views"])[:8]:
    print(f"  {r['views']:>5}v {r['at'][:10]} {r['title'][:80]}")
# analytics (needs the analytics scope; skipped if not granted)
try:
    an = build("youtubeAnalytics", "v2", credentials=creds())
    end = dt.date.today(); start = end - dt.timedelta(days=365)
    r = an.reports().query(ids="channel==MINE", startDate=str(start), endDate=str(end), metrics="views,estimatedMinutesWatched,subscribersGained").execute()
    v, m, s = r["rows"][0]
    print(f"\nLAST 365 DAYS: views {v}, watch hours {m/60:.1f}, subs gained {s}")
except Exception as e:
    print("\n(watch-hours analytics not available with this token:", str(e)[:100], ")")
