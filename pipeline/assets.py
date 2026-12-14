"""生成站点静态资产：分享卡（og:image）、favicon、apple-touch-icon。"""
from __future__ import annotations

import textwrap

FONT_CANDIDATES = [
    "/System/Library/Fonts/PingFang.ttc",
    "/System/Library/Fonts/Hiragino Sans GB.ttc",
    "/System/Library/Fonts/STHeiti Medium.ttc",
    "/usr/share/fonts/truetype/noto/NotoSansCJK-Regular.ttc",
]

BG = (251, 250, 247)
INK = (27, 29, 34)
MUTED = (107, 113, 123)
ACCENT = (166, 64, 47)


def _font(size, index=0):
    from PIL import ImageFont
    for path in FONT_CANDIDATES:
        try:
            return ImageFont.truetype(path, size, index=index)
        except Exception:
            continue
    return ImageFont.load_default()


def _is_cjk(ch):
    return "\u4e00" <= ch <= "\u9fff" or ch in "，。、；：！？（）《》—…·"


def _wrap(text, width):
    """按显示宽度折行：中文可任意断行，英文单词不拆开。"""
    lines, line, last_break = [], "", 0
    for ch in text:
        line += ch
        if _is_cjk(ch) or ch == " ":
            last_break = len(line)
        if len(line) >= width:
            if last_break > width * 0.55:
                lines.append(line[:last_break].rstrip())
                line = line[last_break:].lstrip()
            else:
                lines.append(line)
                line = ""
            last_break = 0
    if line.strip():
        lines.append(line.strip())
    return lines


def og_card(site, day, out_path, width=1200, height=630):
    """每天一张分享卡：品牌 + 日期 + 头条标题。"""
    from PIL import Image, ImageDraw

    img = Image.new("RGB", (width, height), BG)
    d = ImageDraw.Draw(img)

    pad = 76
    d.text((pad, pad - 6), site.get("title", ""), font=_font(30), fill=MUTED)

    title = ""
    for it in (day.get("zh") or day.get("en") or []):
        title = it.get("title") or ""
        break

    y = 190
    d.line([(pad, y - 46), (pad + 64, y - 46)], fill=ACCENT, width=4)
    d.text((pad, y - 30), day.get("date", ""), font=_font(30), fill=MUTED)

    y += 30
    size = 54
    lines = _wrap(title, 18)[:3]
    f = _font(size)
    while lines and d.textlength(lines[0], font=f) > width - pad * 2:
        size -= 4
        f = _font(size)
        lines = _wrap(title, max(10, int(18 * 54 / max(size, 1))))[:3]
    for line in lines:
        d.text((pad, y), line, font=f, fill=INK)
        y += int(size * 1.38)

    summary = ""
    for it in (day.get("zh") or day.get("en") or []):
        summary = it.get("summary") or ""
        break
    if summary:
        y += 14
        fs = _font(29)
        for line in _wrap(summary, 40)[:2]:
            if y > height - 120:
                break
            d.text((pad, y), line, font=fs, fill=MUTED)
            y += 44

    d.text((pad, height - pad - 14), "中文 10 条 · 英文 10 条 · 每日更新",
           font=_font(25), fill=MUTED)

    out_path.parent.mkdir(parents=True, exist_ok=True)
    img.save(out_path, "PNG", optimize=True)
    return out_path


def favicon(out_dir):
    """SVG favicon（浏览器标签）+ PNG touch icon（主屏/收藏）。"""
    from PIL import Image, ImageDraw

    (out_dir / "favicon.svg").write_text(
        '<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 64 64">'
        '<rect width="64" height="64" rx="12" fill="#a6402f"/>'
        '<text x="32" y="43" font-size="34" font-weight="700" '
        'font-family="-apple-system,PingFang SC,Helvetica" fill="#fff" '
        'text-anchor="middle">F</text></svg>',
        encoding="utf-8",
    )

    for size, name in ((180, "apple-touch-icon.png"), (512, "icon-512.png")):
        img = Image.new("RGB", (size, size), ACCENT)
        d = ImageDraw.Draw(img)
        f = _font(int(size * 0.56))
        d.text((size / 2, size * 0.52), "F", font=f, fill=(255, 255, 255), anchor="mm")
        img.save(out_dir / name, "PNG", optimize=True)

    return "favicon.svg"