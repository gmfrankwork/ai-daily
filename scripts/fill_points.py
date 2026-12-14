"""给仍缺要点的条目做最后兜底：单条逐个生成，放宽条数要求。"""
import json
import sys

from pipeline import body, config, curate

SYS = {
    "zh": "为一条 AI 日报新闻写 2–3 条「核心要点」，每条 25–45 字。"
          "要点必须补充已有汇总里没有的信息：机制、数字、时间表或限制。"
          "材料有限时，可以写已知的具体事实（谁、什么产品、什么政策、什么时间）。"
          "禁止编造。只输出 JSON：{{\"points\": [\"\", \"\"]}}",
    "en": "Write 2–3 core bullets (15–30 words each) for one news item. "
          "Bullets must add details the existing summary lacks: mechanism, figures, timeline, limits. "
          "If material is thin, state the concrete knowns. Never invent. "
          'Output JSON only: {{"points": ["", ""]}}',
}


def main():
    st = config.load()
    fixed = 0
    for f in sorted(st.daily_dir.glob("*.json")):
        day = json.loads(f.read_text(encoding="utf-8"))
        done = False
        for lang in ("zh", "en"):
            for it in day.get(lang, []):
                if it.get("points"):
                    continue
                src = ""
                for _ in range(2):
                    body.enrich(st, [it], char_limit=1500)
                    src = (it.get("body_text") or "").strip()
                    if len(src) > 400:
                        break
                ref = it["title"] + " " + (it.get("summary") or "") + " " + src
                prompt = (f"标题: {it['title']}\n已有汇总: {it.get('summary') or ''}\n"
                          f"原文: {src[:1000] or '(抓取失败，只能依据标题和汇总)'}")
                try:
                    raw = curate._call_llm(st, lang, prompt, system=SYS[lang])
                    pts = curate._parse_json(raw).get("points") or []
                except Exception:
                    continue
                kept = []
                for x in pts:
                    x = str(x).strip()
                    if not x or curate._is_filler(x) or curate._wrong_lang(lang, x):
                        continue
                    if curate._nums(x) - curate._nums(ref):
                        continue
                    if curate._overlap(x, it["title"] + " " + (it.get("summary") or "")) >= 0.8:
                        continue
                    kept.append(x[:110])
                if len(kept) >= 2:
                    it["points"] = kept[:3]
                    fixed += 1
                    done = True
                it.pop("body_text", None)
                it.pop("core", None)
        if done:
            f.write_text(json.dumps(day, ensure_ascii=False, indent=2), encoding="utf-8")
    print("补齐", fixed, "条")


if __name__ == "__main__":
    sys.exit(main())
