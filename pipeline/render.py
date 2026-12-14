from __future__ import annotations

import json
import shutil
from datetime import datetime, timedelta, timezone
from xml.sax.saxutils import escape

from jinja2 import Environment, FileSystemLoader, select_autoescape

from . import assets as assets_mod
from . import config

TEMPLATES = config.ROOT / "templates"


def _env():
    return Environment(
        loader=FileSystemLoader(str(TEMPLATES)),
        autoescape=select_autoescape(["html", "xml"]),
        trim_blocks=True,
        lstrip_blocks=True,
    )


def _analytics(settings):
    """配了 token 才注入 beacon；否则返回 None（模板里 if 判断）。"""
    token = (settings.get("analytics") or {}).get("cloudflare_token", "").strip()
    return {"token": token} if token else None


def _now(settings):
    return datetime.now(timezone(timedelta(hours=settings.site["timezone_offset"])))


def load_published(settings) -> list:
    days = []
    if settings.daily_dir.exists():
        for path in settings.daily_dir.glob("*.json"):
            data = json.loads(path.read_text(encoding="utf-8"))
            if data.get("status") == "published":
                days.append(data)
    return sorted(days, key=lambda d: d["date"], reverse=True)


WEEKDAYS = ["周一", "周二", "周三", "周四", "周五", "周六", "周日"]

def load_xhot(settings) -> list:
    """Load X热点简报 from data/xhot/*.json (newest first).

    产品构成：中文 10 + 英文 10（见 llm.pick）+ X热点若干组（条数以当天 JSON 为准，不读配置里的固定条数）；
    目标每天 07:00 Asia/Shanghai 由 scripts/daily.sh 发布。X 抓取钩子待接。
    """
    xdir = config.ROOT / "data" / "xhot"
    briefs = []
    if xdir.exists():
        for path in sorted(xdir.glob("*.json"), reverse=True):
            data = json.loads(path.read_text(encoding="utf-8"))
            if not data.get("date"):
                data["date"] = path.stem
            briefs.append(data)
    return briefs


def _xhot_stories(brief) -> list:
    """Story list for an X day: flat stories, else sections/stories, else legacy topics."""
    stories = list(brief.get("stories") or [])
    if not stories:
        for sec in brief.get("sections") or []:
            stories.extend(sec.get("stories") or [])
    if not stories:
        for t in brief.get("topics") or []:
            stories.append(t)
    return stories


def _xhot_story_titles(brief) -> list:
    return [s["title"] for s in _xhot_stories(brief) if s.get("title")]


def _xhot_count(brief) -> int:
    """Item count for the latest X issue (stories, else storyCount/topicCount)."""
    if not brief:
        return 0
    titles = _xhot_story_titles(brief)
    return len(titles) or brief.get("storyCount") or brief.get("topicCount") or 0


def _xhot_rail_data(briefs) -> list:
    """左侧日期轨，窗口与中文/英文选题一致：最近 20 期。"""
    out = []
    for b in briefs[:20]:
        titles = _xhot_story_titles(b)
        out.append({
            "date": b["date"],
            "weekday": _weekday(b["date"]),
            "count": len(titles) or b.get("storyCount") or b.get("topicCount") or 0,
            "top": (titles[0] if titles else "")[:40],
        })
    return out


def _xhot_toc(brief) -> list:
    toc = []
    for i, s in enumerate(_xhot_stories(brief), 1):
        if not s.get("id"):
            continue
        toc.append({"id": s["id"], "rank": i, "title": s.get("title") or s["id"]})
    if brief.get("others"):
        toc.append({"id": "others", "rank": "·", "title": "其他"})
    return toc


def _xhot_entries(briefs) -> list:
    entries = []
    for b in briefs:
        titles = _xhot_story_titles(b)
        title = titles[0] if titles else (b.get("title") or b["date"])
        title_short = title if len(title) <= 22 else title[:22] + "…"
        leads = " · ".join(
            (tp[:28] + ("…" if len(tp) > 28 else ""))
            for tp in titles[:2]
        )
        y, m, d = b["date"].split("-")
        count = len(titles)
        if not count:
            count = b.get("storyCount") or b.get("topicCount") or 0
        entries.append({
            "date": b["date"],
            "day": d,
            "ym": f"{y}.{m}",
            "weekday": _weekday(b["date"]),
            "title_short": title_short,
            "lead": leads or (b.get("summary") or ""),
            "count": count,
        })
    return entries




def _rail_data(days):
    out = []
    for d in days[:20]:
        first = (d.get("zh") or d.get("en") or [{}])[0]
        out.append({"date": d["date"], "weekday": _weekday(d["date"]),
                    "count": len(d.get("zh") or []) + len(d.get("en") or []),
                    "top": (first.get("title") or "")[:40]})
    return out


def _make_qr(url, out_path):
    """把站点地址生成二维码 SVG，供页尾扫码使用。"""
    try:
        import qrcode
        import qrcode.image.svg as svg
        img = qrcode.make(url, image_factory=svg.SvgPathImage, box_size=10, border=2)
        out_path.parent.mkdir(parents=True, exist_ok=True)
        img.save(str(out_path))
        return out_path.name
    except Exception as exc:  # 生成失败不影响站点构建
        print(f"  ! 二维码生成失败: {exc}")
        return None


def _search_index(days):
    items = []
    for d in days:
        for lang in ("zh", "en"):
            for it in d.get(lang) or []:
                items.append({"d": d["date"], "t": it["title"], "u": it["url"],
                              "s": it.get("summary") or "", "src": it.get("source") or "",
                              "p": f"d/{d['date']}-{lang}.html"})
    return items


def _weekday(date_str):
    try:
        d = datetime.strptime(date_str, "%Y-%m-%d")
        return WEEKDAYS[d.weekday()]
    except (ValueError, TypeError):
        return ""


def _split_lead(day, only=None):
    """头条 = 中文榜第 1 条（没有中文时退到英文），两级排版：1 条大稿 + 紧凑列表。"""
    zh, en = day.get("zh") or [], day.get("en") or []
    if only == "zh":
        en = []
    elif only == "en":
        zh = []
    if zh:
        return zh[0], "zh", zh[1:], en
    if en:
        return en[0], "en", zh, en[1:]
    return None, "", zh, en


def _meta(settings, day, only=None, is_index=False, override=None, page_path=None):
    """页面级 og/canonical 信息。"""
    base = settings.site.get("base_url", "").rstrip("/")
    date = day.get("date", "")
    lead = (day.get("zh") or day.get("en") or [{}])[0]
    desc = (lead.get("summary") or settings.site.get("subtitle") or "")[:110]
    title = settings.site["title"] if is_index else f"{date} · {settings.site['title']}"
    path = page_path or ("index.html" if is_index else f"d/{date}.html")
    if override:
        title, desc, path = override.get("title", title), override.get("desc", desc), override["path"]
    return {
        "page_title": title,
        "page_desc": desc,
        "page_url": f"{base}/{path}",
        "page_image": f"{base}/assets/og-{date}.png" if date else f"{base}/assets/og-default.png",
    }


def _render_day(env, settings, day, *, out_path, root, draft=False, mode_note=None,
                nav=None, recent=None, is_index=False, only=None, template="day.html",
                date_list=None, total_days=0, current="", page_path=None, xhot_count=0):
    lead, lead_lang, rest_zh, rest_en = _split_lead(day, only)
    if only == "en":
        toc = [{"rank": it["rank"], "title": it["title"], "id": f"item-{it['rank']}"}
               for it in (day.get("en") or [])]
    else:
        toc = [{"rank": it["rank"], "title": it["title"], "id": f"item-{it['rank']}"}
               for it in (day.get("zh") or [])]
    html = env.get_template(template).render(
        site=settings.site, day=day, root=root, draft=draft,
        publish_hour=settings.site.get("publish_hour", 8),
        mode_note=mode_note, analytics=_analytics(settings),
        nav=nav or {}, recent=recent or [], is_index=is_index,
        date_list=date_list or [], total_days=total_days, current=current,
        lead=lead, lead_lang=lead_lang, rest_zh=rest_zh, rest_en=rest_en,
        only=only, suffix=("-" + only) if only else "", toc=toc,
        xhot_count=xhot_count,
        **_meta(settings, day, only=only, is_index=is_index, page_path=page_path),
        weekday=_weekday(day.get("date", "")),
    )
    out_path.parent.mkdir(parents=True, exist_ok=True)
    out_path.write_text(html, encoding="utf-8")


def preview(settings, day) -> str:
    """渲染草稿到 site/_draft/preview.html，人工在浏览器里看这一页。"""
    env = _env()
    out = settings.site_dir / "_draft" / "preview.html"
    mode_note = None
    if day.get("mode") == "heuristic":
        mode_note = "当前为降级模式（未调用大模型或调用失败），条目按分数排序，摘要取自原文描述。"
    _render_day(env, settings, day, out_path=out, root="../", draft=True, mode_note=mode_note)
    return str(out)


def _rfc822(date_str, hour=8):
    try:
        dt = datetime.strptime(date_str, "%Y-%m-%d").replace(
            hour=hour, tzinfo=timezone(timedelta(hours=8)))
        return dt.strftime("%a, %d %b %Y %H:%M:%S +0800")
    except (ValueError, TypeError):
        return ""


def _rss(settings, days, out_path):
    base = settings.site["base_url"].rstrip("/")
    items = []
    for day in days[:30]:
        entries = []
        pub = _rfc822(day["date"])
        for it in (day["zh"] + day["en"]):
            entries.append(
                f"    <item>\n"
                f"      <title>{escape(it['title'])}</title>\n"
                f"      <link>{escape(it['url'])}</link>\n"
                f"      <guid isPermaLink=\"false\">{escape(it['url'])}</guid>\n"
                f"      <description>{escape(it.get('summary') or '')}</description>\n"
                f"      <pubDate>{pub}</pubDate>\n"
                f"    </item>"
            )
        if entries:
            items.append((day, "\n".join(entries)))

    chunks = []
    for day, block in items:
        chunks.append(block)

    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<rss version="2.0"><channel>\n'
        f"  <title>{escape(settings.site['title'])}</title>\n"
        f"  <link>{base}</link>\n"
        f"  <description>{escape(settings.site['subtitle'])}</description>\n"
        f"  <language>zh-CN</language>\n"
        f"  <lastBuildDate>{datetime.now(timezone.utc).strftime('%a, %d %b %Y %H:%M:%S +0000')}</lastBuildDate>\n"
        + "\n".join(chunks)
        + "\n</channel></rss>\n"
    )
    out_path.write_text(xml, encoding="utf-8")


def build(settings) -> dict:
    """从 data/daily/*.json 中所有已发布期次全量重建站点（幂等）。"""
    env = _env()
    site_dir = settings.site_dir
    (site_dir / "assets").mkdir(parents=True, exist_ok=True)
    (site_dir / "d").mkdir(parents=True, exist_ok=True)
    shutil.copy(TEMPLATES / "style.css", site_dir / "assets" / "style.css")
    _make_qr(settings.site.get("base_url", "").rstrip("/") + "/", site_dir / "assets" / "qr.svg")
    assets_mod.favicon(site_dir / "assets")
    (site_dir / "manifest.webmanifest").write_text(json.dumps({
        "name": settings.site["title"],
        "short_name": "AI 新闻",
        "start_url": "/",
        "display": "standalone",
        "background_color": "#fbfaf7",
        "theme_color": "#fbfaf7",
        "icons": [{"src": "/assets/icon-512.png", "sizes": "512x512", "type": "image/png"}],
    }, ensure_ascii=False, indent=2), encoding="utf-8")

    days = load_published(settings)   # 按日期倒序
    xbriefs = load_xhot(settings)
    xhot_count = _xhot_count(xbriefs[0] if xbriefs else None)

    # 每天一张分享卡
    for d in days:
        try:
            assets_mod.og_card(settings.site, d, site_dir / "assets" / f"og-{d['date']}.png")
        except Exception as exc:
            print(f"  ! 分享卡生成失败 {d['date']}: {exc}")
    if days:
        try:
            assets_mod.og_card(settings.site, days[0], site_dir / "assets" / "og-default.png")
        except Exception:
            pass
    for i, day in enumerate(days):
        nav = {
            "newer": days[i - 1]["date"] if i > 0 else None,
            "older": days[i + 1]["date"] if i + 1 < len(days) else None,
        }
        rail = _rail_data(days)
        for only in (None, "zh", "en"):
            suffix = f"-{only}" if only else ""
            _render_day(env, settings, day,
                        out_path=site_dir / "d" / f"{day['date']}{suffix}.html",
                        root="../", nav=nav, recent=days[:7], only=only, date_list=rail,
                        current=only or "day", page_path=f"d/{day['date']}{suffix}.html")
        if day.get("papers") and (settings.get("papers") or {}).get("enabled"):
            _render_day(env, settings, day, out_path=site_dir / "d" / f"{day['date']}-papers.html",
                        root="../", nav=nav, template="papers.html")

    # 归档按月份分组
    months, order = {}, []
    for d in days:
        key = d["date"][:7]
        if key not in months:
            months[key] = []
            order.append(key)
        months[key].append(dict(d, top_title=(d["zh"] or d["en"] or [{}])[0].get("title", "")))
    grouped = [{"month": m, "days": months[m],
                "zh": sum(len(x["zh"]) for x in months[m]),
                "en": sum(len(x["en"]) for x in months[m])} for m in order]

    archive = env.get_template("archive.html")
    (site_dir / "archive.html").write_text(
        archive.render(site=settings.site, months=grouped, total=len(days),
                       root="", analytics=_analytics(settings), current="archive"), encoding="utf-8")

    if days:
        latest = days[0]
        _render_day(env, settings, latest, out_path=site_dir / "index.html", root="",
                    recent=[dict(d, weekday=_weekday(d["date"])) for d in days[:4]],
                    is_index=True, template="home.html", total_days=len(days), current="home",
                    page_path="index.html", xhot_count=xhot_count)
        if latest.get("papers") and (settings.get("papers") or {}).get("enabled"):
            nav0 = {"newer": None, "older": days[1]["date"] if len(days) > 1 else None}
            _render_day(env, settings, latest, out_path=site_dir / "papers.html", root="",
                        nav=nav0, template="papers.html", is_index=True)
        rail = _rail_data(days)
        for only, name in (("zh", "zh.html"), ("en", "en.html")):
            nav0 = {"newer": None,
                    "older": days[1]["date"] if len(days) > 1 else None}
            _render_day(env, settings, latest, out_path=site_dir / name, root="",
                        nav=nav0, only=only, date_list=rail, current=only, page_path=name)
    else:
        (site_dir / "index.html").write_text(
            env.get_template("base.html").render(
                site=settings.site, root="",
                publish_hour=settings.site.get("publish_hour", 8), draft=False,
                analytics=_analytics(settings)),
            encoding="utf-8")

    (site_dir / "404.html").write_text(
        env.get_template("404.html").render(
            site=settings.site, root="/", analytics=_analytics(settings),
            publish_hour=settings.site.get("publish_hour", 8)), encoding="utf-8")
    (site_dir / "search.html").write_text(
        env.get_template("search.html").render(
            site=settings.site, root="", analytics=_analytics(settings), current="search",
            publish_hour=settings.site.get("publish_hour", 8)), encoding="utf-8")
    (site_dir / "search-index.json").write_text(
        json.dumps({"generated_at": datetime.now(timezone.utc).isoformat(),
                    "items": _search_index(days)}, ensure_ascii=False),
        encoding="utf-8")

    # X热点（本站自有编辑标准：官方／评测一手 + 可核验数字；列表 + 日详页）
    (site_dir / "x").mkdir(parents=True, exist_ok=True)
    x_editor = ""
    if xbriefs:
        latest = xbriefs[0]
        x_editor = (
            latest.get("editor_note_list")
            or latest.get("editor_note")
            or latest.get("summary")
            or ""
        )
    x_rail = _xhot_rail_data(xbriefs)
    (site_dir / "x.html").write_text(
        env.get_template("x.html").render(
            site=settings.site, root="", analytics=_analytics(settings),
            current="x", total=len(xbriefs), entries=_xhot_entries(xbriefs),
            editor_note=x_editor, date_list=x_rail,
            publish_hour=settings.site.get("publish_hour", 8)),
        encoding="utf-8")
    for xb in xbriefs:
        stories = _xhot_stories(xb)
        sections = xb.get("sections") or []
        (site_dir / "x" / f"{xb['date']}.html").write_text(
            env.get_template("x_day.html").render(
                site=settings.site, root="../", analytics=_analytics(settings),
                current="x", brief=xb, weekday=_weekday(xb["date"]),
                stories=stories, sections=sections, date_list=x_rail, toc=_xhot_toc(xb),
                publish_hour=settings.site.get("publish_hour", 8)),
            encoding="utf-8")

    base = settings.site.get("base_url", "").rstrip("/")
    urls = [("index.html", 1.0), ("zh.html", 0.9), ("en.html", 0.9),
            ("x.html", 0.85), ("archive.html", 0.6), ("search.html", 0.3)]
    for d in days:
        urls.append((f"d/{d['date']}.html", 0.8))
        urls.append((f"d/{d['date']}-zh.html", 0.7))
        urls.append((f"d/{d['date']}-en.html", 0.7))
    for xb in xbriefs:
        urls.append((f"x/{xb['date']}.html", 0.75))
    entries = []
    for path, prio in urls:
        loc = f"{base}/{path}"
        if path.startswith("d/"):
            lastmod = path.split("/")[1][:10]
        else:
            lastmod = days[0]["date"] if days else ""
        entries.append(
            f"  <url><loc>{escape(loc)}</loc>"
            + (f"<lastmod>{lastmod}</lastmod>" if lastmod else "")
            + f"<priority>{prio}</priority></url>")
    (site_dir / "sitemap.xml").write_text(
        '<?xml version="1.0" encoding="UTF-8"?>\n'
        '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">\n'
        + "\n".join(entries) + "\n</urlset>\n", encoding="utf-8")
    (site_dir / "robots.txt").write_text(
        "User-agent: *\nAllow: /\n\n"
        f"Sitemap: {base}/sitemap.xml\n", encoding="utf-8")

    _rss(settings, days, site_dir / "rss.xml")
    return {"days": len(days), "latest": days[0]["date"] if days else None, "xhot": len(xbriefs)}