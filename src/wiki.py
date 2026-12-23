"""Free Wikipedia (MediaWiki API) lookups that ground the "सच" fact scripts. No key needed."""
from __future__ import annotations

import re
import time

import requests

UA = "HorrorFactsBot/1.0 (automated educational video scripts; non-commercial)"


def _api(lang: str, **params) -> dict:
    params = {"format": "json", "formatversion": "2", **params}
    for attempt in range(4):
        r = requests.get(f"https://{lang}.wikipedia.org/w/api.php", params=params,
                         headers={"User-Agent": UA}, timeout=30)
        if r.status_code == 429 or r.status_code >= 500:
            time.sleep(5 * (attempt + 1))
            continue
        r.raise_for_status()
        return r.json()
    r.raise_for_status()
    return {}


def article(title: str, lang: str = "en", max_chars: int = 14000) -> dict | None:
    """{'title','url','text','hindi_title'} for an existing article (redirects followed), else None."""
    d = _api(lang, action="query", prop="extracts|info|langlinks", explaintext=1, inprop="url",
             lllang="hi", redirects=1, titles=title)
    pages = d.get("query", {}).get("pages", [])
    if not pages or pages[0].get("missing") or pages[0].get("invalid"):
        return None
    p = pages[0]
    text = p.get("extract") or ""
    # drop reference-only tails ("See also", "References", "External links", …)
    text = re.split(r"\n==+ ?(See also|References|Notes|External links|Further reading|Bibliography) ?==+",
                    text)[0]
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    if len(text) < 400:  # stubs are too thin to make a video from without inventing things
        return None
    ll = p.get("langlinks") or []
    return {"title": p["title"], "url": p.get("fullurl") or f"https://{lang}.wikipedia.org/wiki/"
            + p["title"].replace(" ", "_"), "text": text[:max_chars],
            "hindi_title": ll[0].get("title") if ll else None}
