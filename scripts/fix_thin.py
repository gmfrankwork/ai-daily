"""给信息量过少的条目重新抓正文并重写（含放宽兜底）。"""
import json
import sys

from pipeline import body, config, curate

RELAXED = {
    "zh": "为下面每条写：summary（40–80 字，说清是什么；出现专有名词要跟 ≤14 字的功能解释，"
          "让外行也能看懂，或直接描述它能干什么）+ 2–3 条要点（每条 25–45 字）。"
          "材料有限时也要写出已知的具体信息（谁、什么时候、什么产品/政策、什么数字），"
          "禁止编造。输出 JSON：{{\"picks\": [{{\"id\": 0, \"summary\": \"...\", \"points\": [\"\", \"\"]}}]}}",
    "en": "For each item write summary (25–45 words) + 2–3 bullets (15–30 words). "
          "Even with limited material, state the concrete knowns (who, when, which product/policy, what numbers). "
          "Never invent. Output JSON: {{\"picks\": [{{\"id\": 0, \"summary\": \"...\", \"points\": [\"\", \"\"]}}]}}",
}


def thin(items, limit=120):
    return [it for it in items
            if len(it.get("summary") or "") + sum(len(p) for p in it.get("points") or []) < limit]


def main():
    st = config.load()
    fixed = 0
    for f in sorted(st.daily_dir.glob("*.json")):
        day = json.loads(f.read_text(encoding="utf-8"))
        for lang in ("zh", "en"):
            items = thin(day.get(lang, []))
            if not items:
                continue
            # 强制重抓正文（清缓存）
            for it in items:
                p = body._cache_path(it["url"])
                if p.exists():
                    p.unlink()
            body.enrich(st, items, char_limit=1600)

            lines = []
            for i, it in enumerate(items):
                src = (it.get("body_text") or "").strip()
                if lang == "en":
                    lines.append(f"[{i}] Headline: {it['title']}\n    Source: {src[:1400] or '(fetch failed, headline only)'}")
                else:
                    lines.append(f"[{i}] 标题: {it['title']}\n    原文: {src[:1400] or '(抓取失败，仅标题)'}")
            try:
                raw = curate._call_llm(st, lang, "\n".join(lines), system=RELAXED[lang])
                picks = curate._parse_json(raw).get("picks", [])
            except Exception as exc:
                print(f"  ! {day['date']} {lang} 失败: {exc}")
                continue
            for p in picks:
                try:
                    i = int(p.get("id", -1))
                except (TypeError, ValueError):
                    continue
                if not (0 <= i < len(items)):
                    continue
                it = items[i]
                s = (p.get("summary") or "").strip()
                pts = [str(x).strip() for x in (p.get("points") or []) if str(x).strip()]
                if s and not curate._is_filler(s) and not curate._wrong_lang(lang, s):
                    it["summary"] = s[:200]
                pts = [x for x in pts if not curate._wrong_lang(lang, x)]
                if pts:
                    it["points"] = [x[:110] for x in pts[:3]]
                if it.get("summary") or it.get("points"):
                    fixed += 1
            f.write_text(json.dumps(day, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"{day['date']} {lang}: 处理 {len(items)} 条")
    print("完成，修改", fixed, "条")


if __name__ == "__main__":
    sys.exit(main())
