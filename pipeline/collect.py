from __future__ import annotations

import calendar
import hashlib
import html
import re
import time
from datetime import datetime, timedelta, timezone
from typing import Optional

import feedparser
import httpx

from . import config

TAG_RE = re.compile(r"<[^>]+>")
WS_RE = re.compile(r"\s+")
GNEWS_SUFFIX = re.compile(r"\s+-\s+[^-]{2,40}$")


def clean_text(raw: Optional[str], limit: int = 400) -> str:
    if not raw:
        return ""
    txt = html.unescape(TAG_RE.sub(" ", raw))
    txt = WS_RE.sub(" ", txt).strip()
    return txt[:limit]


def uid_for(url: str) -> str:
    return hashlib.sha1(url.encode("utf-8")).hexdigest()[:12]


def normalize_url(url: str) -> str:
    url = (url or "").strip()
    url = re.sub(r"[?&](utm_[^&]+|ref|source|fbclid)=[^&]*", "", url)
    return url.rstrip("?&/") if url.endswith(("?", "&", "/")) else url


def _entry_time(entry) -> Optional[float]:
    for key in ("published_parsed", "updated_parsed", "created_parsed"):
        val = entry.get(key)
        if val:
            try:
                return float(calendar.timegm(val))
            except (OverflowError, ValueError, TypeError):
                continue
    return None


def _item(source, title, url, published_ts, summary="", engagement=0.0, outlet=None, estimated=False):
    return {
        "uid": uid_for(url),
        "title": clean_text(title, 200),
        "url": url,
        "source_id": source["id"],
        # Google News 之类聚合器：显示真实媒体名，而不是“Google News 中文”
        "source_name": outlet or source["name"],
        "tier": int(source.get("tier", 3)),
        "lang": source["lang"],
        "published_ts": published_ts,
        # True 表示列表页拿不到真实发布时间（如量子位 HTML），不能享受"新鲜度"加分
        "time_estimated": estimated,
        "summary": clean_text(summary),
        "engagement": engagement,
    }


def _get(client, url, retries=2):
    """部分站点 TLS 偶发 EOF，重试一次基本能过。"""
    last = None
    for attempt in range(retries + 1):
        try:
            resp = client.get(url)
            resp.raise_for_status()
            return resp
        except Exception as exc:  # noqa: BLE001
            last = exc
            if attempt < retries:
                time.sleep(1.2 * (attempt + 1))
    raise last


# ── 各类抓取器 ────────────────────────────────────────
def _fetch_rss(client, source, cfg):
    resp = _get(client, source["url"])
    feed = feedparser.parse(resp.content)
    now = time.time()
    items = []
    for entry in feed.entries[: cfg["max_per_source"]]:
        url = normalize_url(entry.get("link", ""))
        title = entry.get("title", "")
        if not url or not title:
            continue
        # Google News 标题尾部会带 " - 来源名"
        if "news.google.com" in url:
            title = GNEWS_SUFFIX.sub("", title)
        ts = _entry_time(entry) or now
        outlet = (entry.get("source") or {}).get("title") if "news.google.com" in url else None
        if outlet:
            if any(b in outlet for b in source.get("outlet_blacklist", [])):
                continue
            allow = source.get("outlet_whitelist") or []
            if allow and not any(w.lower() in outlet.lower() for w in allow):
                continue
        items.append(_item(source, title, url, ts, entry.get("summary", ""), outlet=outlet))
    return items


def _fetch_hn(client, source, cfg):
    resp = _get(client, source["url"])
    hits = resp.json().get("hits", [])
    items = []
    for hit in hits[: cfg["max_per_source"]]:
        title = hit.get("title") or hit.get("story_title")
        if not title:
            continue
        url = normalize_url(hit.get("url") or f"https://news.ycombinator.com/item?id={hit['objectID']}")
        ts = hit.get("created_at_i") or time.time()
        points = hit.get("points") or 0
        items.append(_item(source, title, url, ts, hit.get("story_text", ""), min(points / 400.0, 1.0)))
    return items


def _fetch_reddit(client, source, cfg):
    resp = _get(client, source["url"])
    children = resp.json().get("data", {}).get("children", [])
    items = []
    for child in children[: cfg["max_per_source"]]:
        d = child.get("data", {})
        title, permalink = d.get("title"), d.get("permalink")
        if not title or not permalink:
            continue
        url = normalize_url(d.get("url_overridden_by_dest") or f"https://www.reddit.com{permalink}")
        score = d.get("score") or 0
        items.append(_item(source, title, url, d.get("created_utc") or time.time(),
                           d.get("selftext", ""), min(score / 800.0, 1.0)))
    return items


_MONTHS = {
    "jan": 1, "feb": 2, "mar": 3, "apr": 4, "may": 5, "jun": 6,
    "jul": 7, "aug": 8, "sep": 9, "oct": 10, "nov": 11, "dec": 12,
}


def _parse_list_date(text: str):
    """列表页日期。英文月份手写映射，避免 strptime %b 受系统 locale 影响。"""
    text = (text or "").strip()
    if not text:
        return None
    for fmt in ("%Y/%m/%d", "%Y-%m-%d", "%Y%m%d", "%Y.%m.%d"):
        try:
            return datetime.strptime(text, fmt)
        except ValueError:
            continue
    m = re.fullmatch(r"([A-Za-z]{3})\s+(\d{1,2}),\s+(\d{4})", text)
    if not m:
        return None
    mon = _MONTHS.get(m.group(1).lower())
    if not mon:
        return None
    try:
        return datetime(int(m.group(3)), mon, int(m.group(2)))
    except ValueError:
        return None


def _resolve_url(source, url: str) -> str:
    """绝对路径、站内根路径、相对当前列表页三种都接成绝对 URL。"""
    if url.startswith(("http://", "https://")):
        return url
    origin = re.match(r"^(https?://[^/]+)", source["url"]).group(1)
    if url.startswith("/"):
        return origin + url
    base = source["url"].split("?", 1)[0].rsplit("/", 1)[0]
    return base + "/" + url.lstrip("./")


def _fetch_html(client, source, cfg):
    """站点没 RSS 时直接抽列表页。pattern 用命名分组 url/title/date。"""
    resp = _get(client, source["url"])
    pattern = re.compile(source["pattern"])
    items, seen = [], set()
    for m in pattern.finditer(resp.text):
        g = m.groupdict()
        url = g.get("url")
        if not url or url in seen:
            continue
        title = clean_text(g.get("title") or "", 200)
        if len(title) < 5:      # 同一 URL 常先出现缩略图包裹的锚点，先校验标题再入库
            continue
        url = _resolve_url(source, url)
        seen.add(url)
        ts = time.time()
        parsed = _parse_list_date(g.get("date") or "")
        # 抽到了日期就按当天 10:00（北京时间）计，并参与新鲜度；抽不到仍标记为估算
        estimated = parsed is None
        if parsed:
            dt = parsed.replace(hour=10, tzinfo=timezone(timedelta(hours=8)))
            ts = min(dt.timestamp(), time.time())
        items.append(_item(source, title, normalize_url(url), ts, estimated=estimated))
        if len(items) >= cfg["max_per_source"]:
            break
    return items


FETCHERS = {"rss": _fetch_rss, "hn": _fetch_hn, "reddit": _fetch_reddit,
            "json": _fetch_rss, "html": _fetch_html}


# ── 过滤 ─────────────────────────────────────────────
def _keyword_hit(settings, lang, text) -> bool:
    haystack = text.lower()
    return any(k.lower() in haystack for k in settings.rank["lang_keywords"].get(lang, []))


def collect(settings) -> dict:
    cfg = settings.collect
    sources = config.load_sources()
    headers = {"User-Agent": cfg["user_agent"], "Accept": "*/*"}
    items, report, seen = [], [], set()

    with httpx.Client(timeout=cfg["timeout_seconds"], headers=headers, follow_redirects=True) as client:
        for source in sources:
            row = {"id": source["id"], "name": source["name"], "lang": source["lang"], "ok": False,
                   "fetched": 0, "kept": 0, "error": ""}
            # 低频源（官方博客、深度媒体）可单独放宽时效窗口
            cutoff = time.time() - source.get("window_hours", cfg["window_hours"]) * 3600
            try:
                src_cfg = dict(cfg, max_per_source=source.get("max_per_source", cfg["max_per_source"]))
                raw = FETCHERS[source.get("type", "rss")](client, source, src_cfg)
                row["fetched"] = len(raw)
                kept = 0
                for it in raw:
                    if it["published_ts"] < cutoff:
                        continue
                    if source.get("filter_keywords") and not _keyword_hit(
                        settings, source["lang"], it["title"] + " " + it["summary"]
                    ):
                        continue
                    if it["url"] in seen:
                        continue
                    seen.add(it["url"])
                    items.append(it)
                    kept += 1
                row.update(ok=True, kept=kept)
            except Exception as exc:  # 单个源失败不影响整体
                row["error"] = f"{type(exc).__name__}: {exc}"[:160]
            report.append(row)

    failed = [r for r in report if not r["ok"]]
    if failed and len(failed) >= len(sources) * 0.3:
        # 大面积失败通常是网络/代理尚未就绪，等一会儿整体重试一次
        print(f"  · {len(failed)} 个源失败，30 秒后重试整轮")
        time.sleep(30)
        retry = {row["id"]: row for row in failed}
        with httpx.Client(timeout=cfg["timeout_seconds"], headers=headers, follow_redirects=True) as client:
            for source in sources:
                if source["id"] not in retry:
                    continue
                row = retry[source["id"]]
                try:
                    src_cfg = dict(cfg, max_per_source=source.get("max_per_source", cfg["max_per_source"]))
                    raw = FETCHERS[source.get("type", "rss")](client, source, src_cfg)
                    cutoff = time.time() - source.get("window_hours", cfg["window_hours"]) * 3600
                    kept = 0
                    for it in raw:
                        if it["published_ts"] < cutoff:
                            continue
                        if source.get("filter_keywords") and not _keyword_hit(
                            settings, source["lang"], it["title"] + " " + it["summary"]):
                            continue
                        if it["url"] in seen:
                            continue
                        seen.add(it["url"])
                        items.append(it)
                        kept += 1
                    row.update(ok=True, kept=kept, fetched=len(raw), error="")
                except Exception as exc:
                    row["error"] = f"{type(exc).__name__}: {exc}"[:160]

    return {"collected_at": datetime.now(timezone.utc).isoformat(), "items": items, "report": report}


def save_raw(settings, payload) -> str:
    settings.raw_dir.mkdir(parents=True, exist_ok=True)
    day = datetime.now(timezone(timedelta(hours=settings.site["timezone_offset"]))).strftime("%Y-%m-%d")
    path = settings.raw_dir / f"{day}.raw.json"
    import json
    path.write_text(json.dumps(payload, ensure_ascii=False, indent=2), encoding="utf-8")
    return str(path)