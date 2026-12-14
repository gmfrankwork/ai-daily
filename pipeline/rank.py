from __future__ import annotations

import re
import time

STOP_EN = set(
    "the a an and or of for to in on with by is are was were be as at from this that its it "
    "new now how why what will can you your we our they their after before over".split()
)
PUNCT = re.compile(r"[^\w\u4e00-\u9fff]+")


def tokens(title: str, lang: str) -> set:
    t = title.lower()
    if lang == "zh":
        chars = PUNCT.sub("", t)
        return {chars[i : i + 2] for i in range(len(chars) - 1)}
    words = {w for w in PUNCT.sub(" ", t).split() if len(w) > 2 and w not in STOP_EN}
    return words


def jaccard(a: set, b: set) -> float:
    if not a or not b:
        return 0.0
    inter = len(a & b)
    return inter / (len(a) + len(b) - inter)


def cluster(items, threshold=0.45):
    """同语言内做贪心聚类：标题词集相似度高 → 同一事件。"""
    clusters = []
    for it in sorted(items, key=lambda x: (-x["tier"], -x["published_ts"])):
        toks = tokens(it["title"], it["lang"])
        it["_tokens"] = toks
        best, best_sim = None, 0.0
        for c in clusters:
            if c["lang"] != it["lang"]:
                continue
            sim = jaccard(toks, c["_tokens"])
            if sim > best_sim:
                best, best_sim = c, sim
        if best is not None and best_sim >= threshold:
            best["members"].append(it)
            best["_tokens"] |= toks
        else:
            clusters.append({"lang": it["lang"], "members": [it], "_tokens": set(toks)})
    return clusters


def score_cluster(c, cfg, now) -> dict:
    members = c["members"]
    canonical = min(members, key=lambda m: (m["tier"], -m["published_ts"]))
    # 独立来源数（同源多篇只算一家）
    sources = {m["source_id"] for m in members}
    tier = cfg["tier_weight"].get(canonical["tier"], cfg["tier_weight"][3])
    cross = cfg["cross_source_bonus"] * max(len(sources) - 1, 0)
    age_h = max((now - canonical["published_ts"]) / 3600, 0)
    # 时间靠猜的源不给新鲜度分，否则它们永远"最新"，会长期霸榜
    recency = 0.0 if all(m.get("time_estimated") for m in members) else \
        cfg["recency_max"] * max(1 - age_h / cfg.get("_window", 36), 0)
    engagement = cfg["engagement_max"] * max(m["engagement"] for m in members)

    return {
        "lang": c["lang"],
        "title": canonical["title"],
        "url": canonical["url"],
        "source": canonical["source_name"],
        "published_ts": canonical["published_ts"],
        "summary_raw": canonical["summary"],
        "dup_sources": sorted({m["source_name"] for m in members}),
        # 同一事件的其他报道（每个媒体一条链接），供页面内展开查看
        "dup_links": [
            {"source": name, "url": url}
            for name, url in {m["source_name"]: m["url"]
                              for m in sorted(members, key=lambda x: x["tier"])}.items()
            if url != canonical["url"]
        ],
        "cross_count": len(sources),
        "tier": canonical["tier"],
        "score": round(tier + cross + recency + engagement, 2),
        "breakdown": {"tier": round(tier, 2), "cross": round(cross, 2),
                      "recency": round(recency, 2), "engagement": round(engagement, 2)},
    }


def rank(items, settings) -> list:
    cfg = dict(settings.rank)
    cfg["_window"] = settings.collect["window_hours"]
    now = time.time()
    clusters = cluster(items, cfg["cluster_threshold"])
    scored = [score_cluster(c, cfg, now) for c in clusters]

    drops = [p.lower() for p in (cfg.get("drop_title_patterns") or [])]
    if drops:
        scored = [s for s in scored if not any(p in s["title"].lower() for p in drops)]

    chars = cfg.get("drop_title_contains") or []
    if chars:
        scored = [s for s in scored if not any(c in s["title"] for c in chars)]

    # 中文榜里出现纯英文标题，多半是外文版转载
    scored = [s for s in scored
              if s["lang"] != "zh" or re.search(r"[\u4e00-\u9fff]", s["title"])]

    scored.sort(key=lambda x: -x["score"])
    return scored