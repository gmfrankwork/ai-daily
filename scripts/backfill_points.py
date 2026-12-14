"""为已发布数据补「要点卡」（points），并清掉旧的事实转述字段。"""
import json
import sys

from pipeline import body, config, curate


def main():
    st = config.load()
    for f in sorted(st.daily_dir.glob("*.json")):
        day = json.loads(f.read_text(encoding="utf-8"))
        for lang in ("zh", "en"):
            items = [it for it in day.get(lang, []) if not it.get("points")]
            if items:
                body.enrich(st, items, char_limit=900)
                entries, pool = [], []
                for it in items:
                    pool.append({"body_text": it.get("body_text", ""),
                                 "summary_raw": it.get("summary", "")})
                    entries.append({"_pool_idx": len(pool) - 1, "title": it["title"],
                                    "source": it.get("source", ""),
                                    "summary": it.get("summary", "")})
                curate._digests(st, lang, entries, pool)
                for e, it in zip(entries, items):
                    if e.get("points"):
                        it["points"] = e["points"]
            for it in day.get(lang, []):
                it.pop("digest", None)
                it.pop("excerpt", None)
                it.pop("body_text", None)
        f.write_text(json.dumps(day, ensure_ascii=False, indent=2), encoding="utf-8")
        n = sum(1 for lang in ("zh", "en") for it in day.get(lang, []) if it.get("points"))
        print(f"{day['date']}: 要点卡 {n}/20")


if __name__ == "__main__":
    sys.exit(main())
