#!/usr/bin/env python3
"""Site production collector for nabz365.com via public WP REST.

Reads all published posts (paginated) plus category/tag names and
merges them into the encrypted reporting bundle under data.site,
starting from the bundle currently published on GitHub so Telegram /
Instagram snapshots are never rolled back. Traffic numbers are NOT
collected here: GA4 viewer access is still pending, and no traffic
figure is invented. The report password is read from its local file
and never printed.
"""
import html, json, os, re, sys, urllib.request
from datetime import datetime, timezone
from zoneinfo import ZoneInfo

BASE = "https://nabz365.com/wp-json/wp/v2"
HERE = os.path.dirname(os.path.abspath(__file__))
PASSWORD_FILE = os.path.join(HERE, "..", "hidden_files",
                             "report-password.txt")
BUNDLE_URL = ("https://raw.githubusercontent.com/hasanejraei/"
              "nabz365-reports/main/data/bundle.enc.json")
UA = {"User-Agent": "Mozilla/5.0 (nabz365 reporting collector)"}


def get_json(url):
    req = urllib.request.Request(url, headers=UA)
    with urllib.request.urlopen(req, timeout=60) as r:
        return json.loads(r.read().decode()), r.headers


def strip_html(s):
    return html.unescape(re.sub(r"<[^>]+>", " ", s or "")).strip()


def fetch_terms(kind):
    """id -> name for categories/tags, paginated."""
    out, page = {}, 1
    while True:
        items, headers = get_json(
            f"{BASE}/{kind}?per_page=100&page={page}"
            "&_fields=id,name,slug,count")
        for it in items:
            out[it["id"]] = it
        if page >= int(headers.get("X-WP-TotalPages") or 1):
            return out
        page += 1


def collect_site():
    cats = fetch_terms("categories")
    tags = fetch_terms("tags")
    posts, page, total = [], 1, None
    while True:
        items, headers = get_json(
            f"{BASE}/posts?per_page=100&page={page}&orderby=date"
            "&order=asc&_fields=id,date,slug,link,title,excerpt,"
            "categories,tags,author")
        total = int(headers.get("X-WP-Total") or len(items))
        for p in items:
            excerpt = re.sub(r"\s+", " ",
                             strip_html((p.get("excerpt") or {})
                                        .get("rendered")))
            posts.append({
                "id": p["id"],
                "d": (p.get("date") or "")[:10],
                "t": (p.get("date") or "")[11:16],
                "title": strip_html((p.get("title") or {})
                                    .get("rendered")),
                "link": p.get("link"),
                "slug": p.get("slug"),
                "cats": [cats[c]["name"] for c in p.get("categories", [])
                         if c in cats],
                "tags": [tags[t]["name"] for t in p.get("tags", [])
                         if t in tags],
                "author": p.get("author"),
                "excerpt": excerpt[:200],
            })
        if page >= int(headers.get("X-WP-TotalPages") or 1):
            break
        page += 1
    now = datetime.now(timezone.utc)
    return {
        "posts": posts,
        "categories": [{"name": c["name"], "slug": c["slug"],
                        "count": c["count"]}
                       for c in sorted(cats.values(),
                                       key=lambda x: -x["count"])],
        "total": total if total is not None else len(posts),
        "collected_at": now.astimezone(
            ZoneInfo("Asia/Tehran")).isoformat(timespec="minutes"),
        "collected_at_utc": now.isoformat(timespec="seconds"),
        "traffic": None,  # GA4 viewer access pending; never invented
    }


def merge_into(obj):
    """Collect and set obj['data']['site']; returns the site dict."""
    site = collect_site()
    obj.setdefault("data", {})["site"] = site
    return site


def main():
    sys.path.insert(0, HERE)
    from crypto_bundle import encrypt, decrypt
    password = open(PASSWORD_FILE).read().strip()
    try:
        req = urllib.request.Request(BUNDLE_URL, headers=UA)
        with urllib.request.urlopen(req, timeout=30) as r:
            bundle = json.loads(r.read().decode())
        source = "github"
    except Exception:
        bundle = json.load(open(os.path.join(HERE, "data",
                                             "bundle.enc.json")))
        source = "local-fallback"
    obj = decrypt(bundle, password)
    site = merge_into(obj)
    out = os.path.join(HERE, "data", "bundle.enc.json")
    json.dump(encrypt(obj, password), open(out, "w"))
    dates = [p["d"] for p in site["posts"] if p["d"]]
    print(f"site: {len(site['posts'])} posts "
          f"({min(dates) if dates else '-'}..{max(dates) if dates else '-'})"
          f", total={site['total']}, bundle from {source}, "
          f"collected {site['collected_at']}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
