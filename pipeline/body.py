from __future__ import annotations

import hashlib
import json
import re
from concurrent.futures import ThreadPoolExecutor, as_completed

import httpx

from . import config

DROP_BLOCKS = re.compile(r"<(script|style|nav|footer|header|aside|form|noscript)[^>]*>.*?</\1>",
                         re.S | re.I)
DROP_TAGS = re.compile(r"<[^>]+>")
WS = re.compile(r"\s+")
PARA = re.compile(r"<p[^>]*>(.*?)</p>", re.S | re.I)


def extract_text(html: str) -> str:
    """极简正文抽取：优先 <p> 段落，退化为整页去标签。"""
    body = DROP_BLOCKS.sub(" ", html or "")
    paras = [DROP_TAGS.sub(" ", p) for p in PARA.findall(body)]
    text = " ".join(p for p in paras if len(p.strip()) > 30)
    if len(text) < 200:
        text = DROP_TAGS.sub(" ", body)
    import html as _html
    return WS.sub(" ", _html.unescape(text)).strip()


def _cache_dir():
    d = config.ROOT / "data" / "cache" / "body"
    d.mkdir(parents=True, exist_ok=True)
    return d


def _cache_path(url: str):
    return _cache_dir() / (hashlib.sha1(url.encode()).hexdigest()[:16] + ".json")


def _fetch_one(client, url, limit):
    cached = _cache_path(url)
    if cached.exists():
        try:
            return json.loads(cached.read_text(encoding="utf-8")).get("text", "")
        except (json.JSONDecodeError, OSError):
            pass
    text = ""
    try:
        resp = client.get(url)
        if resp.status_code == 200 and "html" in resp.headers.get("content-type", ""):
            text = extract_text(resp.text)[:limit]
    except Exception:  # 抓不到正文不影响主流程
        text = ""
    try:
        cached.write_text(json.dumps({"url": url, "text": text}, ensure_ascii=False), encoding="utf-8")
    except OSError:
        pass
    return text


def enrich(settings, items, char_limit=None):
    """给候选条目补上原文正文，显著改善摘要质量（RSS 描述经常是空的）。"""
    limit = char_limit or settings.llm.get("body_chars", 700)
    headers = {"User-Agent": settings.collect["user_agent"],
               "Accept": "text/html,application/xhtml+xml"}
    with httpx.Client(timeout=settings.llm.get("body_timeout", 8), headers=headers,
                      follow_redirects=True, limits=httpx.Limits(max_connections=8)) as client:
        with ThreadPoolExecutor(max_workers=8) as pool:
            futures = {pool.submit(_fetch_one, client, it["url"], limit): it for it in items}
            for fut in as_completed(futures):
                it = futures[fut]
                try:
                    it["body_text"] = fut.result()
                except Exception:
                    it["body_text"] = ""
    got = sum(1 for it in items if it.get("body_text"))
    return got