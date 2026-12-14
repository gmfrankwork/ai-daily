from __future__ import annotations

import json
import re
import time

import feedparser
import httpx

from . import config


def _hf(client, limit):
    try:
        resp = client.get(f"https://huggingface.co/api/daily_papers?limit={limit}")
        resp.raise_for_status()
        data = resp.json()
    except Exception:
        return []
    out = []
    for x in data:
        p = x.get("paper") or {}
        if not p.get("id") or not p.get("title"):
            continue
        out.append({
            "aid": p["id"],
            "title": p["title"],
            "abstract": (p.get("summary") or "")[:900],
            "ai_summary": (p.get("ai_summary") or "")[:600],
            "keywords": (p.get("ai_keywords") or [])[:6],
            "upvotes": int(p.get("upvotes") or 0),
            "comments": int(x.get("numComments") or 0),
            "org": ((p.get("organization") or {}).get("fullname") or ""),
            "github": p.get("githubRepo") or "",
            "url": f"https://huggingface.co/papers/{p['id']}",
            "arxiv": f"https://arxiv.org/abs/{p['id']}",
            "published": x.get("publishedAt") or "",
            "source": "HF Daily",
        })
    return out


def _arxiv(client, per_cat=20):
    q = "cat:cs.CL+OR+cat:cs.AI+OR+cat:cs.LG"
    url = (f"https://export.arxiv.org/api/query?search_query={q}"
           f"&sortBy=submittedDate&sortOrder=descending&max_results={per_cat}")
    try:
        resp = client.get(url)
        resp.raise_for_status()
        feed = feedparser.parse(resp.content)
    except Exception:
        return []
    out = []
    for e in feed.entries:
        aid = (e.get("id") or "").rsplit("/", 1)[-1]
        raw_id = re.sub(r"v\d+$", "", aid)          # 2610.12345v1 → 2610.12345
        ts = e.get("published_parsed")
        out.append({
            "aid": raw_id,
            "title": (e.get("title") or "").replace("\n", " ").strip(),
            "abstract": (e.get("summary") or "").replace("\n", " ")[:900],
            "ai_summary": "",
            "keywords": [t.get("term") for t in (e.get("tags") or [])][:6],
            "upvotes": 0,
            "comments": 0,
            "org": "",
            "github": "",
            "url": f"https://huggingface.co/papers/{raw_id}",
            "arxiv": f"https://arxiv.org/abs/{raw_id}",
            "published": time.strftime("%Y-%m-%dT%H:%M:%SZ",
                                       ts) if ts else "",
            "source": "arXiv",
        })
    return out


def fetch(settings):
    cfg = settings.get("papers") or {}
    headers = {"User-Agent": settings.collect["user_agent"]}
    with httpx.Client(timeout=25, headers=headers, follow_redirects=True) as client:
        hf = _hf(client, cfg.get("hf_limit", 30))
        ax = _arxiv(client, cfg.get("arxiv_limit", 20))

    # 同一篇论文（同 arXiv id）只留一条，优先保留 HF 那条（带投票）
    merged, seen = [], set()
    for it in hf + ax:
        if it["aid"] in seen:
            continue
        seen.add(it["aid"])
        merged.append(it)

    # 排序：社区投票 > 讨论数 > 新鲜度（HF 的投票是最接近"热点"的信号）
    def score(it):
        return it["upvotes"] * 3 + it["comments"] * 2

    merged.sort(key=score, reverse=True)
    return merged


SYSTEM = """你是 AI 研究简报的编辑，读者是想跟上研究进展的工程师（不是研究员本人）。
从候选论文里挑出 {pick} 篇，标准：
1. 方法或结果有实质新意（不是换个数据集刷点的增量工作）
2. 对做产品/工程的人有参考价值（能力边界、可复现性、成本）
3. 社区讨论热度（候选里标了投票数）
排除：纯理论、纯综述、纯 benchmark 复现、明显水刊。

对每篇输出：
- summary：中文一句话说清「这篇做了什么」，必须包含方法名或关键机制，不要复述标题的意思
- why：中文一句话说清「为什么值得看」，落到能力或工程影响上

严格只输出 JSON：{{"picks": [{{"id": 0, "summary": "...", "why": "..."}}]}}"""


def curate(settings, items):
    cfg = settings.get("papers") or {}
    pick = cfg.get("pick", 5)
    pool = items[: cfg.get("candidates", 20)]
    if not pool:
        return []

    key = config.api_key(settings)
    if not key:
        return _fallback(pool, pick)

    lines = []
    for i, p in enumerate(pool):
        lines.append(f"[{i}] {p['title']}\n"
                     f"    投票 {p['upvotes']} | 讨论 {p['comments']} | {p['org'] or '机构未标注'}\n"
                     f"    摘要: {(p['ai_summary'] or p['abstract'])[:420]}")
    try:
        from .curate import _call_llm, _parse_json
        raw = _call_llm(settings, "zh", "\n".join(lines), system=SYSTEM.format(pick=pick))
        picks = _parse_json(raw).get("picks", [])
    except Exception as exc:
        print(f"  ! 论文策展失败，按投票排序: {exc}")
        return _fallback(pool, pick)

    out = []
    for i, p in enumerate(picks[:pick]):
        try:
            idx = int(p.get("id", -1))
        except (TypeError, ValueError):
            continue
        if not (0 <= idx < len(pool)):
            continue
        out.append(_entry(pool[idx], i + 1, p.get("summary"), p.get("why")))
    return out or _fallback(pool, pick)


def _entry(p, rank, summary, why):
    return {
        "rank": rank,
        "title": p["title"],
        "url": p["arxiv"] or p["url"],
        "hf_url": p["url"],
        "org": p["org"],
        "upvotes": p["upvotes"],
        "comments": p["comments"],
        "github": p["github"],
        "keywords": p["keywords"][:4],
        "summary": (summary or "").strip()[:220],
        "why": (why or "").strip()[:120],
        "source": p["source"],
        "llm": bool(summary),
    }


def _fallback(pool, pick):
    return [_entry(p, i + 1,
                   (p["ai_summary"] or p["abstract"])[:180], "")
            for i, p in enumerate(pool[:pick])]