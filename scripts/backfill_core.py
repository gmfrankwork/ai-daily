"""为已发布条目生成「核心摘要」（一段式改写），并清掉旧的 points/digest。"""
import json
import sys

from pipeline import body, config, curate


def main(argv):
    st = config.load()
    only = argv[1] if len(argv) > 1 else None
    for f in sorted(st.daily_dir.glob("*.json")):
        if only and only not in f.name:
            continue
        day = json.loads(f.read_text(encoding="utf-8"))
        for lang in ("zh", "en"):
            items = day.get(lang, [])
            if not items:
                continue
            body.enrich(st, items, char_limit=2000)
            entries, pool = [], []
            for it in items:
                pool.append({"body_text": it.get("body_text", ""),
                             "summary_raw": it.get("summary", "")})
                entries.append({"_pool_idx": len(pool) - 1, "title": it["title"],
                                "source": it.get("source", ""),
                                "summary": it.get("summary", "")})
            n = curate._digests(st, lang, entries, pool)

            # 正文抓取失败的条目：只用标题+已有摘要写保守版核心摘要
            for e, it in zip(entries, items):
                if e.get("core") or (it.get("body_text") or "").strip():
                    continue
                try:
                    prompt = (f"Headline: {it['title']}\n"
                              f"Known summary: {it.get('summary') or '(none)'}\n\n"
                              "The source page could not be read. Write a conservative core summary "
                              "(50-90 words) using ONLY facts present in the headline and known summary. "
                              "Never add numbers, names or claims that are not in them. "
                              'Output JSON only: {"picks":[{"id":0,"core":"..."}]}')
                    raw = curate._call_llm(st, lang, prompt,
                                           system="You are a careful editor. Never invent facts.")
                    core = (curate._parse_json(raw)["picks"][0].get("core") or "").strip()
                    ref = (it["title"] + " " + (it.get("summary") or ""))
                    if core and not (curate._nums(core) - curate._nums(ref)):
                        e["core"] = core[:520]
                except Exception:
                    pass
            for e, it in zip(entries, items):
                if e.get("core"):
                    it["core"] = e["core"]
            for it in items:
                it.pop("points", None)
                it.pop("digest", None)
                it.pop("body_text", None)
            print(f"{day['date']} {lang}: core {n}/{len(items)}")
        f.write_text(json.dumps(day, ensure_ascii=False, indent=2), encoding="utf-8")


if __name__ == "__main__":
    sys.exit(main(sys.argv))
