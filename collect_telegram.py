#!/usr/bin/env python3
"""Daily public Telegram snapshot for the nabz365 reporting site.

Reads t.me/s/ public previews (no login), appends one snapshot row per
channel and per recent item into data/snapshots.json. Missing values stay
null (unknown), never zero. Trusty Times has no public preview.
"""
import json, os, re, sys, urllib.request
from datetime import datetime, timezone

CHANNELS = ["BankerNews_Official", "EcoTimes_Official", "Trusty_Times_official",
            "Naftalin_News", "petro_times_official", "movie_times_official1"]
OUT = os.path.join(os.path.dirname(__file__), "data", "bundle.enc.json")

def fetch(url):
    req = urllib.request.Request(url, headers={"User-Agent": "Mozilla/5.0"})
    with urllib.request.urlopen(req, timeout=30) as r:
        return r.read().decode("utf-8", "replace")

def parse_views(s):
    s = s.strip().replace(",", "")
    if s.endswith("K"):
        return int(float(s[:-1]) * 1000)
    if s.endswith("M"):
        return int(float(s[:-1]) * 1_000_000)
    return int(s) if s.isdigit() else None

def snapshot(handle):
    html = fetch(f"https://t.me/s/{handle}")
    if "tgme_channel_info" not in html and "tgme_widget_message" not in html:
        return {"handle": handle, "public_preview": False, "subscribers": None, "items": []}
    m = re.search(r'([\d.,]+[KM]?)\s*(?:subscribers|مشترک)', html)
    subs = parse_views(m.group(1)) if m else None
    items = []
    for block in re.findall(r'tgme_widget_message_wrap.*?(?=tgme_widget_message_wrap|$)', html, re.S):
        mid = re.search(rf'data-post="{re.escape(handle)}/(\d+)"', block)
        if not mid:
            continue
        views = re.search(r'tgme_widget_message_views">([^<]+)<', block)
        date = re.search(r'datetime="([^"]+)"', block)
        reactions = sum(int(x) for x in re.findall(r'class="tgme_reaction"[^>]*>.*?</i>(\d+)</span>', block, re.S))
        items.append({"id": int(mid.group(1)),
                      "published_at": date.group(1) if date else None,
                      "views": parse_views(views.group(1)) if views else None,
                      "reactions": reactions})
    return {"handle": handle, "public_preview": True, "subscribers": subs, "items": items}

def main():
    now = datetime.now(timezone.utc).isoformat()
    rows = []
    for h in CHANNELS:
        try:
            rows.append(snapshot(h))
        except Exception as e:  # keep the run alive; record the gap
            rows.append({"handle": h, "public_preview": None, "subscribers": None,
                         "items": [], "error": str(e)})
    password = os.environ.get("REPORT_PASSWORD")
    if not password:
        print("REPORT_PASSWORD is not set", file=sys.stderr)
        return 1
    from crypto_bundle import encrypt, decrypt
    bundle_obj = decrypt(json.load(open(OUT)), password)
    bundle_obj["snapshots"]["snapshots"].append({"observed_at_utc": now, "channels": rows})
    bundle_obj["data"]["generated"] = now[:10]
    json.dump(encrypt(bundle_obj, password), open(OUT, "w"))
    print(now, [(r["handle"], r["subscribers"], len(r["items"])) for r in rows])

if __name__ == "__main__":
    sys.exit(main())
