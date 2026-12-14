"""按新约束重生成 kind / summary / points（保留原有选题，不重新挑选）。"""
import json
import sys

from pipeline import body, config, curate

SYSTEM = {
    "zh": "你在整理 AI 日报条目。给定标题和原文，输出三项：\n"
          "1. kind：新闻形态，从「产品发布/模型发布/技术文章/开源项目/融资并购/政策监管/诉讼/行业数据/观点评论/其他」中选一个\n"
          "2. summary（汇总内容）：80–140 字，写成连贯的一段话，说清 谁 + 做了什么 + 关键数字或结果；"
          "**必须让外行看懂核心概念**（专有名词要紧跟 ≤14 字的功能解释），"
          "若标题有营销夸张（重磅/炸裂）必须用事实校准形态\n"
          "3. points（核心要点）：3–4 条，每条 25–45 字，一条一个侧面"
          "（机制/关键数字/时间表/限制），严禁复述 summary 已有的内容\n"
          "禁止评价、禁止编造材料里没有的数字与结论。\n"
          "严格只输出 JSON：{{\"picks\": [{{\"id\": 0, \"kind\": \"...\", \"summary\": \"...\", \"points\": [\"\", \"\"]}}]}}",
    "en": "You are editing AI-briefing entries. Given the headline and source text, output:\n"
           "1. kind: 产品发布/模型发布/技术文章/开源项目/融资并购/政策监管/诉讼/行业数据/观点评论/其他 (Chinese label)\n"
           "2. summary: 25–45 words stating what this actually is; correct hype in the headline\n"
           "3. points: 3–4 bullets (18–32 words each) adding information absent from headline and summary; "
           "cover mechanism/figures, background/cause, shipped outcome or timeline, limits\n"
           "No evaluative language, never invent numbers.\n"
           "Output JSON only: {{\"picks\": [{{\"id\": 0, \"kind\": \"...\", \"summary\": \"...\", \"points\": [\"\", \"\"]}}]}}",
}


def _apply(it, lang, p, src):
    """把模型输出写回条目，返回有效要点条数。"""
    if p.get("kind"):
        it["kind"] = str(p["kind"])[:12]
    summ = (p.get("summary") or "").strip()
    if (summ and not (curate._nums(summ) - curate._nums(src))
            and not curate._is_filler(summ) and not curate._wrong_lang(lang, summ)):
        it["summary"] = summ[:220]
    pts, ref = [], it["title"] + " " + (it.get("summary") or "")
    for x in (p.get("points") or []):
        x = str(x).strip()
        if not x or curate._is_filler(x) or curate._wrong_lang(lang, x):
            continue
        if curate._nums(x) - curate._nums(src):
            continue
        if curate._overlap(x, ref) >= 0.72:
            continue
        pts.append(x[:110])
    if len(pts) >= 2:
        it["points"] = pts[:4]
    return len(pts)


def process(st, lang, items):
    body.enrich(st, items, char_limit=1500)
    lines = []
    for i, it in enumerate(items):
        if lang == "en":
            lines.append(f"[{i}] Headline: {it['title']}\n    Source: {(it.get('body_text') or '')[:1400]}")
        else:
            lines.append(f"[{i}] 标题: {it['title']}\n    原文: {(it.get('body_text') or '')[:1400]}")
    prompt = "\n".join(lines)
    raw = curate._call_llm(st, lang, prompt, system=SYSTEM[lang])
    picks = curate._parse_json(raw).get("picks", [])
    for p in picks:
        try:
            i = int(p.get("id", -1))
        except (TypeError, ValueError):
            continue
        if not (0 <= i < len(items)):
            continue
        it = items[i]
        src = (it.get("body_text") or "")
        if p.get("kind"):
            it["kind"] = str(p["kind"])[:12]
        summ = (p.get("summary") or "").strip()
        if (summ and not (curate._nums(summ) - curate._nums(src))
                and not curate._is_filler(summ) and not curate._wrong_lang(lang, summ)):
            it["summary"] = summ[:200]
        pts, ref = [], it["title"] + it.get("summary", "")
        for x in (p.get("points") or []):
            x = str(x).strip()
            if not x or curate._is_filler(x):
                continue
            if curate._nums(x) - curate._nums(src):
                continue
            if curate._overlap(x, ref) >= 0.62 or curate._wrong_lang(lang, x):
                continue
            pts.append(x[:110])
        if len(pts) >= 2:
            it["points"] = pts[:4]
    return sum(1 for it in items if it.get("kind"))


def main(argv):
    st = config.load()
    targets = argv[1:] or [p.stem for p in sorted(st.daily_dir.glob("*.json"))]
    for date in targets:
        f = st.daily_dir / f"{date}.json"
        if not f.exists():
            print(f"{date}: 无数据"); continue
        day = json.loads(f.read_text(encoding="utf-8"))
        for lang in ("zh", "en"):
            items = day.get(lang, [])
            if items:
                n = process(st, lang, items)
                print(f"{date} {lang}: kind {n}/{len(items)}")
        f.write_text(json.dumps(day, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main(sys.argv))
