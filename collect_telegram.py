#!/usr/bin/env python3
"""Public Telegram snapshot for the nabz365 reporting site.

Reads t.me/s/ public previews (no login) for all six channels, including
Trusty Times, which is publicly readable. Each run refreshes the channel
table, the latest items with their exact format (text, photo, video,
carousel/album, document, poll, voice, forwarded), and the daily counts
inside the encrypted bundle, and appends a delta snapshot. Missing values
stay null (unknown), never zero.
"""
import html as html_mod
import http.client
import json
import os
import re
import statistics
import sys
import time
import urllib.request
import zlib
from collections import Counter
from datetime import datetime, timedelta, timezone

CHANNELS = ["BankerNews_Official", "EcoTimes_Official", "Trusty_Times_official",
            "Naftalin_News", "petro_times_official", "movie_times_official1"]
NAMES = {"BankerNews_Official": "Banker News", "EcoTimes_Official": "Eco Times",
         "Trusty_Times_official": "Trusty Times", "Naftalin_News": "نفتالین",
         "petro_times_official": "Petro Times", "movie_times_official1": "Movie Times"}
OUT = os.path.join(os.path.dirname(__file__), "data", "bundle.enc.json")


THEMES = [
    ("نفت و انرژی", ["نفت", "گاز", "پتروشیمی", "انرژی", "بنزین", "پالایش", "اوپک", "برق", "نیروگاه", "هلدینگ خلیج"]),
    ("بانک و ارز", ["بانک", "ارز", "دلار", "طلا", "سکه", "نرخ ارز", "مرکز مبادله", "حواله", "نقدینگی", "تورم"]),
    ("بورس و بازار", ["بورس", "بازار سرمایه", "سهام", "شاخص", "سرخطی", "معاملات"]),
    ("بودجه و دولت", ["بودجه", "دولت", "وزیر", "وزارت", "رئیس‌جمهور", "رئیس جمهور", "اعتبارات", "لایحه"]),
    ("مسکن و خودرو", ["مسکن", "خودرو", "اجاره", "خانه", "ماشین"]),
    ("سیاست و مجلس", ["مجلس", "نماینده", "قانون", "قوه قضائیه", "دادگاه", "بازداشت", "دستگیری", "انتخابات", "حکومت"]),
    ("فرهنگ و سینما", ["فیلم", "سریال", "سینما", "اکران", "بازیگر", "کارگردان", "جشنواره", "کتاب", "تئاتر"]),
    ("طنز", ["طنز", "شوخی", "خنده"]),
    ("ورزش", ["فوتبال", "ورزش", "تیم ملی", "بازیکن", "لیگ"]),
    ("بین‌الملل", ["امریکا", "آمریکا", "ترامپ", "اسرائیل", "روسیه", "چین", "اروپا", "عراق", "جنگ", "مذاکرات"]),
    ("اجتماعی", ["مردم", "جامعه", "کارگر", "معلم", "دانشجو", "زنان", "سلامت", "درمان"]),
]

def theme_of(text):
    text = text or ""
    best, score = "سایر", 0
    for name, words in THEMES:
        hits = sum(text.count(w) for w in words)
        if hits > score:
            best, score = name, hits
    return best


def fetch(url):
    """Fetch with gzip and retries; t.me sometimes truncates the stream."""
    best = ""
    for attempt in range(8):
        req = urllib.request.Request(
            url, headers={"User-Agent": "Mozilla/5.0", "Accept-Encoding": "gzip"})
        try:
            with urllib.request.urlopen(req, timeout=30) as r:
                data, complete = r.read(), True
        except http.client.IncompleteRead as e:
            data, complete = e.partial, False
        except Exception:
            time.sleep(1)
            continue
        try:
            text = zlib.decompressobj(31).decompress(data).decode("utf-8", "replace")
        except Exception:
            text = data.decode("utf-8", "replace")
        if len(text) > len(best):
            best = text
        if complete and "</html>" in text:
            return text
        time.sleep(0.5)
    if best:
        return best
    raise RuntimeError(f"fetch failed: {url}")


def parse_views(s):
    s = s.strip().replace(",", "")
    if s.endswith("K"):
        return int(float(s[:-1]) * 1000)
    if s.endswith("M"):
        return int(float(s[:-1]) * 1_000_000)
    return int(s) if s.isdigit() else None


def full_text(block):
    m = re.search(r'tgme_widget_message_text[^>]*>(.*?)</div>\s*(?:<div class="tgme_widget_message_(?:footer|reactions)|$)',
                  block, re.S)
    if not m:
        m = re.search(r'tgme_widget_message_text[^>]*>(.*)', block, re.S)
    if not m:
        return ""
    text = re.sub(r'<br\s*/?>', '\n', m.group(1))
    text = re.sub(r'<[^>]+>', ' ', text)
    return html_mod.unescape(text)


def text_features(block):
    text = full_text(block)
    return {"w": len(text.split()), "ln": len(text),
            "lk": len(re.findall(r'https?://|t\.me/', text)),
            "ht": len(re.findall(r'#\S+', text)),
            "mn": len(re.findall(r'@\w+', text))}


def reaction_types(block):
    out = {}
    for emoji, count in re.findall(
            r'class="tgme_reaction"[^>]*><i[^>]*><b>([^<]+)</b></i>(\d+)</span>', block):
        out[emoji] = out.get(emoji, 0) + int(count)
    return out


def clean_text(block):
    m = re.search(r'tgme_widget_message_text[^>]*>(.*?)</div>\s*(?:<div class="tgme_widget_message_(?:footer|reactions)|$)',
                  block, re.S)
    if not m:
        m = re.search(r'tgme_widget_message_text[^>]*>(.*)', block, re.S)
    if not m:
        return ""
    text = re.sub(r'<br\s*/?>', '\n', m.group(1))
    text = re.sub(r'<[^>]+>', ' ', text)
    text = html_mod.unescape(text)
    lines = [re.sub(r'\s+', ' ', ln).strip(' 🔻🔹📌📰🎥👀🧌🟧') for ln in text.split('\n')]
    lines = [ln for ln in lines if len(ln) > 3]
    return lines[0][:140] if lines else ""


def message_format(block):
    photos = block.count('tgme_widget_message_photo_wrap')
    videos = block.count('tgme_widget_message_video_player')
    grouped = 'tgme_widget_message_grouped_wrap' in block
    forwarded = 'tgme_widget_message_forwarded_from' in block
    if 'tgme_widget_message_poll' in block:
        fmt = 'نظرسنجی'
    elif grouped and photos + videos > 1:
        fmt = 'کاروسل'
    elif videos:
        fmt = 'ویدئو'
    elif photos:
        fmt = 'عکس'
    elif 'tgme_widget_message_document' in block:
        fmt = 'فایل'
    elif 'tgme_widget_message_voice' in block or 'tgme_widget_message_audio' in block:
        fmt = 'صدا'
    elif 'tgme_widget_message_sticker' in block:
        fmt = 'استیکر'
    elif 'message_media_not_supported' in block:
        # Telegram's public preview renders this media type only as
        # "Please open Telegram to view this post" (verified on
        # EcoTimes_Official/682 and movie_times_official1/269,
        # 2026-12-27): the format is known to be a media type the
        # public preview does not support, never "unknown".
        fmt = 'رسانهٔ پشتیبانی‌نشده'
    elif 'tgme_widget_message_location' in block:
        fmt = 'مکان'
    elif 'tgme_widget_message_contact' in block:
        fmt = 'مخاطب'
    elif 'tgme_widget_message_invoice' in block:
        fmt = 'صورتحساب'
    elif 'tgme_widget_message_game' in block:
        fmt = 'بازی'
    elif 'tgme_widget_message_text' in block:
        fmt = 'متن'
    else:
        fmt = 'رسانهٔ پشتیبانی‌نشده'
    if forwarded and fmt in ('عکس', 'ویدئو', 'کاروسل'):
        fmt += ' فورواردی'
    return fmt, photos, videos


def parse_page(handle, page_html):
    items = []
    for block in re.findall(r'tgme_widget_message_wrap.*?(?=tgme_widget_message_wrap|$)',
                            page_html, re.S):
        mid = re.search(rf'data-post="{re.escape(handle)}/(\d+)"', block)
        if not mid:
            continue
        views = re.search(r'tgme_widget_message_views">([^<]+)<', block)
        date = re.search(r'datetime="([^"]+)"', block)
        if not date:
            continue  # truncated block at the edge of a truncated page
        reactions = sum(int(x) for x in re.findall(
            r'class="tgme_reaction"[^>]*>.*?</i>(\d+)</span>', block, re.S))
        fmt, photos, videos = message_format(block)
        items.append({"id": int(mid.group(1)),
                      "published_at": date.group(1) if date else None,
                      "views": parse_views(views.group(1)) if views else None,
                      "reactions": reactions, "format": fmt,
                      "photos": photos, "videos": videos,
                      "topic": clean_text(block), **text_features(block),
                      "rx": reaction_types(block)})
        items[-1]["theme"] = theme_of(items[-1]["topic"])
    return items


def snapshot(handle, max_pages=6):
    page_html = fetch(f"https://t.me/s/{handle}")
    if "tgme_channel_info" not in page_html and "tgme_widget_message" not in page_html:
        return {"handle": handle, "public_preview": False, "subscribers": None,
                "counters": {}, "profile": {}, "items": []}
    title_m = re.search(r'tgme_channel_info_header_title[^>]*><span[^>]*>([^<]+)</span>', page_html)
    desc_m = re.search(r'tgme_channel_info_description[^>]*>(.*?)</div>', page_html, re.S)
    photo_m = re.search(r'tgme_page_photo_image[^>]*src="([^"]+)"', page_html)
    profile = {"title": html_mod.unescape(title_m.group(1)) if title_m else None,
               "description": re.sub(r'<[^>]+>', ' ', desc_m.group(1)).strip()[:200] if desc_m else None,
               "photo": photo_m.group(1) if photo_m else None}
    counters = {}
    for value, kind in re.findall(
            r'counter_value">([^<]+)</span>\s*<span class="counter_type">([^<]+)</span>',
            page_html):
        counters[kind.strip()] = parse_views(value)
    subs = counters.get('subscribers')
    if subs is None:
        m = re.search(r'([\d.,]+[KM]?)\s*(?:subscribers|مشترک)', page_html)
        subs = parse_views(m.group(1)) if m else None
    items, seen = [], set()
    current = page_html
    for _ in range(max_pages):
        page_items = [i for i in parse_page(handle, current) if i["id"] not in seen]
        if not page_items:
            break
        for i in page_items:
            seen.add(i["id"])
            items.append(i)
        oldest = min(i["id"] for i in page_items)
        dates = [i["published_at"][:10] for i in items if i["published_at"]]
        if dates and (datetime.now(timezone.utc).date()
                      - datetime.fromisoformat(min(dates)).date()).days >= 14:
            break
        try:
            current = fetch(f"https://t.me/s/{handle}?before={oldest}")
        except Exception:
            break
    items.sort(key=lambda i: i["id"])
    return {"handle": handle, "public_preview": True, "subscribers": subs,
            "counters": counters, "profile": profile, "items": items}


def med(values):
    values = [v for v in values if v is not None]
    return statistics.median(values) if values else None


def refresh_display(bundle_obj, rows, now):
    """Refresh the tables the page actually renders, for all six channels."""
    data = bundle_obj.setdefault("data", {})
    today = datetime.now(timezone.utc).date()
    daily_dates = [(today - timedelta(days=d)).isoformat() for d in range(9, -1, -1)]
    data["daily_dates"] = daily_dates
    daily, channels, items = {}, [], []
    for row in rows:
        name = NAMES[row["handle"]]
        its = row["items"]
        by_day = Counter(i["published_at"][:10] for i in its if i["published_at"])
        # A day is only counted when the fetched window reaches back to it.
        earliest = min((i["published_at"][:10] for i in its if i["published_at"]),
                       default=None)
        daily[name] = [by_day.get(d, 0) if earliest and d >= earliest else None
                       for d in daily_dates]
        last3 = [d for d in daily_dates[-3:]]
        prev7 = [d for d in daily_dates[:7]]
        latest20 = its[-20:]
        channels.append({
            "name": name, "handle": "@" + row["handle"],
            "subs": row["subscribers"],
            "counters": row.get("counters") or {},
            "posts_cur": sum(by_day.get(d, 0) for d in last3) if its else None,
            "posts_prev": sum(by_day.get(d, 0) for d in prev7) if its else None,
            "med_views": med([i["views"] for i in latest20]),
            "med_react": med([i["reactions"] for i in latest20]),
            "items_read": len(its),
            "formats": dict(Counter(i["format"] for i in its)),
        })
        for i in its[-20:]:
            published = i["published_at"] or ""
            items.append({
                "channel": name, "handle": "@" + row["handle"], "id": i["id"],
                "url": f"https://t.me/{row['handle']}/{i['id']}",
                "date": published[:10], "time": published[11:16],
                "views": i["views"], "reactions": i["reactions"],
                "format": i["format"], "photos": i["photos"], "videos": i["videos"],
                "theme": i.get("theme", "سایر"), "topic": i["topic"]})
    # Keep the Instagram handles the page shows beside each channel.
    old_ig = {c.get("name"): c.get("ig") for c in data.get("channels", [])}
    for c in channels:
        if old_ig.get(c["name"]):
            c["ig"] = old_ig[c["name"]]
    data["channels"] = channels
    data["daily"] = daily
    data["items"] = items
    tg_posts = []
    for row in rows:
        for i in row["items"]:
            published = i["published_at"] or ""
            tg_posts.append({"s": "tg", "c": NAMES[row["handle"]],
                             "d": published[:10], "t": published[11:16],
                             "f": i["format"], "th": i.get("theme", "سایر"),
                             "v": i["views"], "r": i["reactions"], "cm": None,
                             "w": i.get("w"), "lk": i.get("lk"), "ht": i.get("ht"),
                             "mn": i.get("mn"), "rx": i.get("rx") or {},
                             "u": f"https://t.me/{row['handle']}/{i['id']}",
                             "x": i["topic"][:100]})
    ig_posts = [p for p in data.get("posts", []) if p.get("s") == "ig"]
    data["posts"] = tg_posts + ig_posts
    data["telegram_observed"] = now
    data["generated"] = now[:10]


def main():
    now = datetime.now(timezone.utc).isoformat()
    rows = []
    for h in CHANNELS:
        try:
            rows.append(snapshot(h))
        except Exception as e:  # keep the run alive; record the gap
            rows.append({"handle": h, "public_preview": None, "subscribers": None,
                         "counters": {}, "items": [], "error": str(e)})
    password = os.environ.get("REPORT_PASSWORD")
    if not password:
        print("REPORT_PASSWORD is not set", file=sys.stderr)
        return 1
    from crypto_bundle import encrypt, decrypt
    bundle_obj = decrypt(json.load(open(OUT)), password)
    last = bundle_obj.setdefault("last_state", {})
    changes = []
    for r in rows:
        prev = last.get(r["handle"], {})
        entry = {"handle": r["handle"]}
        if prev.get("subscribers") != r["subscribers"]:
            entry["subscribers"] = r["subscribers"]
        changed = [[i["id"], i["views"], i["reactions"], i["published_at"]]
                   for i in r["items"][-20:]
                   if prev.get("items", {}).get(str(i["id"])) != [i["views"], i["reactions"]]]
        if changed:
            entry["items"] = changed
        if len(entry) > 1:
            changes.append(entry)
        if r["items"]:
            last[r["handle"]] = {"subscribers": r["subscribers"],
                                 "items": {str(i["id"]): [i["views"], i["reactions"]]
                                           for i in r["items"][-20:]}}
    bundle_obj.setdefault("snapshots", {}).setdefault("snapshots", []).append(
        {"observed_at_utc": now, "changes": changes})
    if any(r["items"] for r in rows):
        refresh_display(bundle_obj, rows, now)
        history = bundle_obj["data"].setdefault("profile_history", [])
        for r in rows:
            prof = r.get("profile") or {}
            if not prof:
                continue
            prev = [h for h in history if h["handle"] == r["handle"]]
            if not prev or prev[-1].get("title") != prof.get("title") \
                    or prev[-1].get("description") != prof.get("description") \
                    or prev[-1].get("photo") != prof.get("photo"):
                history.append({"handle": r["handle"], "at": now, **prof})
        try:
            from analytics import compute
            bundle_obj["data"]["analytics"] = compute(bundle_obj)
        except Exception as e:
            print("analytics failed", e, file=sys.stderr)
    json.dump(encrypt(bundle_obj, password), open(OUT, "w"))
    print(now, [(r["handle"], r["subscribers"], len(r["items"]),
                 dict(Counter(i["format"] for i in r["items"]))) for r in rows])
    return 0


if __name__ == "__main__":
    sys.exit(main())
