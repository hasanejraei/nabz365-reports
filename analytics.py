#!/usr/bin/env python3
"""Compact analytics over the unified per-post list in the bundle.

Everything is computed from data.posts plus the change-only snapshot
histories. Results are medians with sample sizes; nothing here claims
causation. Missing history stays an explicit small sample, never zero.
"""
import statistics
from collections import Counter, defaultdict
from datetime import datetime, timedelta


def med(values):
    values = [v for v in values if v is not None]
    return statistics.median(values) if values else None


def result(post):
    """One comparable result number per post."""
    if post["s"] == "tg":
        return post.get("v")
    return (post.get("r") or 0) + (post.get("cm") or 0)


def group_med(posts, key):
    groups = defaultdict(list)
    for p in posts:
        groups[key(p)].append(result(p))
    return {k: {"n": len(v), "med": med(v)} for k, v in groups.items() if med(v) is not None}


def best_worst(groups, min_n=3):
    ok = {k: v for k, v in groups.items() if v["n"] >= min_n}
    if not ok:
        return None, None
    best = max(ok.items(), key=lambda kv: kv[1]["med"])
    worst = min(ok.items(), key=lambda kv: kv[1]["med"])
    return ({"k": best[0], **best[1]}, {"k": worst[0], **worst[1]})


def hour_block(post):
    h = int(post["t"][:2]) if post.get("t") else 0
    return "نیمه‌شب تا ۶" if h < 6 else "۶ تا ۱۲" if h < 12 else "۱۲ تا ۱۸" if h < 18 else "۱۸ تا نیمه‌شب"


def weekday(post):
    try:
        return ["دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه", "شنبه", "یکشنبه"][
            datetime.fromisoformat(post["d"]).weekday()]
    except Exception:
        return "نامعلوم"


def effect(posts, flag):
    yes = [result(p) for p in posts if p.get(flag)]
    no = [result(p) for p in posts if not p.get(flag)]
    if len(yes) < 3 or len(no) < 3:
        return None
    return {"yes_n": len(yes), "yes_med": med(yes),
            "no_n": len(no), "no_med": med(no)}


def growth(bundle):
    """Median hourly growth and time-to-90% from snapshot histories."""
    series = defaultdict(list)  # key -> [(observed, value)]
    for snap in bundle.get("snapshots", {}).get("snapshots", []):
        at = snap.get("observed_at_utc")
        for ch in snap.get("changes", []):
            for item in ch.get("items", []):
                if item[1] is not None:
                    series[("tg", ch["handle"], item[0])].append((at, item[1]))
        for ch in snap.get("channels", []):
            for item in ch.get("items", []):
                if item.get("views") is not None:
                    series[("tg", ch["handle"], item["id"])].append((at, item["views"]))
    for snap in bundle.get("instagram_snapshots", []):
        at = snap.get("observed_at_utc")
        for ch in snap.get("changes", []):
            for item in ch.get("posts", []):
                value = item[3] if item[3] is not None else item[1]
                if value is not None:
                    series[("ig", ch["handle"], item[0])].append((at, value))
    rates, lifespans = [], []
    for points in series.values():
        points = sorted(set(points))
        if len(points) < 2:
            continue
        for (t1, v1), (t2, v2) in zip(points, points[1:]):
            hours = (datetime.fromisoformat(t2) - datetime.fromisoformat(t1)).total_seconds() / 3600
            if hours > 0 and v2 >= v1:
                rates.append((v2 - v1) / hours)
        final = points[-1][1]
        if final > 0:
            for t, v in points:
                if v >= 0.9 * final:
                    lifespans.append(
                        (datetime.fromisoformat(t) - datetime.fromisoformat(points[0][0])).total_seconds() / 3600)
                    break
    return {"posts_with_history": sum(1 for v in series.values() if len(set(v)) >= 2),
            "med_hourly_growth": med(rates), "growth_samples": len(rates),
            "med_hours_to_90pct": med(lifespans), "lifespan_samples": len(lifespans)}


def duplicates(posts):
    by_text = defaultdict(list)
    for p in posts:
        key = (p.get("x") or "")[:60].strip()
        if len(key) >= 25:
            by_text[key].append(p)
    dup = [{"x": k, "where": [f'{p["c"]} {p["d"]}' for p in v]}
           for k, v in by_text.items() if len({p["c"] for p in v}) > 1]
    timed = sorted([p for p in posts if p.get("d") and p.get("t")],
                   key=lambda p: p["d"] + p["t"])
    simultaneous = []
    for a, b in zip(timed, timed[1:]):
        try:
            gap = abs((datetime.fromisoformat(b["d"] + "T" + b["t"])
                       - datetime.fromisoformat(a["d"] + "T" + a["t"])).total_seconds())
        except Exception:
            continue
        if gap <= 600 and a["c"] != b["c"] and a["th"] == b["th"]:
            simultaneous.append({"at": a["d"] + " " + a["t"], "th": a["th"],
                                 "a": a["c"], "b": b["c"]})
    return {"duplicates": dup[:20], "simultaneous": simultaneous[:20]}


def heatmap(posts):
    days = ["شنبه", "یکشنبه", "دوشنبه", "سه‌شنبه", "چهارشنبه", "پنجشنبه", "جمعه"]
    blocks = ["نیمه‌شب تا ۶", "۶ تا ۱۲", "۱۲ تا ۱۸", "۱۸ تا نیمه‌شب"]
    out = {}
    for brand in sorted({p["c"] for p in posts}):
        grid = {d: {b: 0 for b in blocks} for d in days}
        for p in posts:
            if p["c"] == brand and weekday(p) in grid:
                grid[weekday(p)][hour_block(p)] += 1
        out[brand] = grid
    return out


def consecutive_effect(posts):
    out = {}
    for brand in sorted({p["c"] for p in posts}):
        for src in ("tg", "ig"):
            mine = sorted([p for p in posts if p["c"] == brand and p["s"] == src
                           and p.get("d") and p.get("t")], key=lambda p: p["d"] + p["t"])
            close, far = [], []
            for a, b in zip(mine, mine[1:]):
                try:
                    gap = (datetime.fromisoformat(b["d"] + "T" + b["t"])
                           - datetime.fromisoformat(a["d"] + "T" + a["t"])).total_seconds() / 3600
                except Exception:
                    continue
                (close if gap < 1 else far).append(result(b))
            if len(close) >= 3 and len(far) >= 3:
                out[brand + "|" + src] = {
                    "close_n": len(close), "close_med": med(close),
                    "far_n": len(far), "far_med": med(far)}
    return out


def weekly_words(posts):
    stop = {"این", "برای", "های", "است", "شود", "شد", "خواهد", "می‌شود", "با", "از", "در", "به", "که", "را", "و", "تا", "بر", "هم", "نیز", "اما", "اگر", "پس", "پیش"}
    out = {}
    for brand in sorted({p["c"] for p in posts}):
        weeks = defaultdict(Counter)
        for p in posts:
            if p["c"] != brand:
                continue
            try:
                wk = str(datetime.fromisoformat(p["d"]).isocalendar()[1])
            except Exception:
                continue
            for w in (p.get("x") or "").split():
                w = w.strip(".,:؛!?()«»#@")
                if len(w) > 3 and w not in stop:
                    weeks[wk][w] += 1
        out[brand] = {wk: c.most_common(8) for wk, c in sorted(weeks.items())}
    return out


def tg_vs_ig(posts):
    out = []
    for brand in sorted({p["c"] for p in posts}):
        tg = [p for p in posts if p["c"] == brand and p["s"] == "tg"]
        ig = [p for p in posts if p["c"] == brand and p["s"] == "ig"]
        pairs = []
        for a in tg:
            key = (a.get("x") or "")[:40].strip()
            if len(key) < 20:
                continue
            for b in ig:
                if key[:25] in (b.get("x") or "") or (b.get("x") or "")[:25] in (a.get("x") or ""):
                    pairs.append({"x": key, "tg_views": a.get("v"),
                                  "ig_likes": b.get("r"), "ig_views": b.get("v")})
                    break
        out.append({"c": brand, "matched": len(pairs), "pairs": pairs[:5],
                    "tg_med_views": med([p.get("v") for p in tg]),
                    "ig_med_likes": med([p.get("r") for p in ig]),
                    "ig_med_views": med([p.get("v") for p in ig])})
    return out


def forecast(bundle):
    """Simple linear forecast from snapshot history, with a wide band."""
    series = defaultdict(list)
    for snap in bundle.get("snapshots", {}).get("snapshots", []):
        at = snap.get("observed_at_utc")
        for ch in snap.get("changes", []):
            if ch.get("subscribers") is not None:
                series[("tg", ch["handle"])].append((at, ch["subscribers"]))
        for ch in snap.get("channels", []):
            if ch.get("subscribers") is not None:
                series[("tg", ch["handle"])].append((at, ch["subscribers"]))
    for snap in bundle.get("instagram_snapshots", []):
        at = snap.get("observed_at_utc")
        for ch in snap.get("changes", []):
            if ch.get("followers") is not None:
                series[("ig", ch["handle"])].append((at, ch["followers"]))
    out = {}
    for (src, handle), points in series.items():
        points = sorted(set(points))
        if len(points) < 2:
            out[src + "|" + handle] = {"points": len(points), "forecast": None}
            continue
        t0 = datetime.fromisoformat(points[0][0])
        xs = [(datetime.fromisoformat(t) - t0).total_seconds() / 86400 for t, _ in points]
        ys = [v for _, v in points]
        span = xs[-1] - xs[0]
        if span < 1:
            out[src + "|" + handle] = {"points": len(points), "span_days": round(span, 2),
                                       "forecast": None}
            continue
        slope = (ys[-1] - ys[0]) / span
        band = max(2, abs(slope) * 7)
        out[src + "|" + handle] = {
            "points": len(points), "span_days": round(span, 1), "now": ys[-1],
            "per_day": round(slope, 2),
            "in_7d": round(ys[-1] + slope * 7),
            "in_7d_low": round(ys[-1] + slope * 7 - band),
            "in_7d_high": round(ys[-1] + slope * 7 + band)}
    return out


def alerts(bundle, posts):
    out = []
    if not posts:
        return out
    last = max(p["d"] for p in posts if p.get("d"))
    for brand in sorted({p["c"] for p in posts}):
        for src in ("tg", "ig"):
            mine = [p for p in posts if p["c"] == brand and p["s"] == src]
            if not mine:
                continue
            newest = max(p["d"] for p in mine)
            silent = (datetime.fromisoformat(last) - datetime.fromisoformat(newest)).days
            if silent >= 2:
                out.append({"kind": "silence", "c": brand, "s": src, "days": silent})
            recent = [result(p) for p in mine if p["d"] >=
                      (datetime.fromisoformat(last) - timedelta(days=2)).date().isoformat()]
            older = [result(p) for p in mine if p["d"] <
                     (datetime.fromisoformat(last) - timedelta(days=2)).date().isoformat()]
            if len(recent) >= 3 and len(older) >= 5 and med(older):
                if med(recent) < 0.5 * med(older):
                    out.append({"kind": "drop", "c": brand, "s": src,
                                "recent_med": med(recent), "older_med": med(older)})
    return out


def compute(bundle):
    posts = bundle.get("data", {}).get("posts", [])
    if not posts:
        return {}
    last = max(p["d"] for p in posts if p.get("d"))
    week_ago = (datetime.fromisoformat(last) - timedelta(days=6)).date().isoformat()
    month_ago = (datetime.fromisoformat(last) - timedelta(days=29)).date().isoformat()
    brands = sorted({p["c"] for p in posts})
    per_media = {}
    for brand in brands:
        mine = [p for p in posts if p["c"] == brand]
        gaps = []
        timed = sorted([p for p in mine if p.get("d") and p.get("t")],
                       key=lambda p: p["d"] + p["t"])
        for a, b in zip(timed, timed[1:]):
            try:
                gaps.append((datetime.fromisoformat(b["d"] + "T" + b["t"])
                             - datetime.fromisoformat(a["d"] + "T" + a["t"])).total_seconds() / 3600)
            except Exception:
                pass
        by_day = Counter(p["d"] for p in mine)
        days = [(datetime.fromisoformat(last) - timedelta(days=d)).date().isoformat()
                for d in range(13, -1, -1)]
        counts = [by_day.get(d, 0) for d in days]
        theme_best, theme_worst = best_worst(group_med(mine, lambda p: p["th"]))
        format_best, _ = best_worst(group_med(mine, lambda p: p["f"]))
        hour_best, _ = best_worst(group_med(mine, hour_block))
        day_best, _ = best_worst(group_med(mine, weekday))
        lengths = sorted(p["w"] for p in mine if p.get("w"))
        short = [p for p in mine if p.get("w") and lengths and p["w"] <= lengths[len(lengths) // 4]]
        long_ = [p for p in mine if p.get("w") and lengths and p["w"] >= lengths[3 * len(lengths) // 4]]
        per_media[brand] = {
            "posts": len(mine), "med_gap_hours": med(gaps),
            "best_hour": hour_best, "best_weekday": day_best,
            "theme_best": theme_best, "theme_worst": theme_worst,
            "format_best": format_best,
            "hashtag_effect": effect(mine, "ht"),
            "link_effect": effect(mine, "lk"),
            "mention_effect": effect(mine, "mn"),
            "short_med": med([result(p) for p in short]), "short_n": len(short),
            "long_med": med([result(p) for p in long_]), "long_n": len(long_),
            "silent_days_14": sum(1 for c in counts if c == 0),
            "busy_day_max_14": max(counts) if counts else None,
            "daily_14": counts, "daily_14_dates": days,
        }
    def share(subset):
        total_v = sum(p.get("v") or 0 for p in subset)
        total_e = sum((p.get("r") or 0) + (p.get("cm") or 0) for p in subset)
        out = {}
        for brand in brands:
            mine = [p for p in subset if p["c"] == brand]
            out[brand] = {
                "views_pct": round(sum(p.get("v") or 0 for p in mine) / total_v * 100, 1) if total_v else None,
                "engagement_pct": round(sum((p.get("r") or 0) + (p.get("cm") or 0) for p in mine) / total_e * 100, 1) if total_e else None,
                "posts": len(mine)}
        return out
    def trend(subset, key):
        groups = defaultdict(list)
        for p in subset:
            if p["s"] == "ig":
                groups[key(p)].append((p.get("r") or 0) + (p.get("cm") or 0))
        return {k: {"n": len(v), "med_engagement": med(v)}
                for k, v in sorted(groups.items())}
    outliers = []
    for brand in brands:
        mine = [p for p in posts if p["c"] == brand and result(p) is not None]
        base = med([result(p) for p in mine])
        if not base:
            continue
        for p in sorted(mine, key=result, reverse=True)[:2]:
            if result(p) >= 5 * base:
                outliers.append({"c": brand, "d": p["d"], "t": p["t"], "f": p["f"],
                                 "th": p["th"], "value": result(p), "med": base,
                                 "x": p["x"][:80], "u": p["u"]})
    return {
        "computed_for": last, "per_media": per_media,
        "share_today": share([p for p in posts if p["d"] == last]),
        "share_week": share([p for p in posts if p["d"] >= week_ago]),
        "share_month": share([p for p in posts if p["d"] >= month_ago]),
        "ig_engagement_by_week": trend(posts, lambda p: p["d"][:4] + "-هفته" + str(
            datetime.fromisoformat(p["d"]).isocalendar()[1])),
        "ig_engagement_by_month": trend(posts, lambda p: p["d"][:7]),
        "growth": growth(bundle),
        "heatmap": heatmap(posts),
        "consecutive": consecutive_effect(posts),
        "weekly_words": weekly_words(posts),
        "tg_vs_ig": tg_vs_ig(posts),
        "forecast": forecast(bundle),
        "alerts": alerts(bundle, posts),
        "outliers": outliers,
        **duplicates(posts),
    }
