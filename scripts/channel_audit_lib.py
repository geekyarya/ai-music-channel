import json, os
from google.oauth2.credentials import Credentials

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

