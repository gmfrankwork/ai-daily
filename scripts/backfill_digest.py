"""为已发布的每日数据补「事实转述」（digest），并移除旧的原文字段（版权）。"""
import json
import sys

from pipeline import body, config, curate


def main():
    st = config.load()
    for f in sorted(st.daily_dir.glob("*.json")):
        day = json.loads(f.read_text(encoding="utf-8"))
        changed = False
        for lang in ("zh", "en"):
            items = [it for it in day.get(lang, []) if not it.get("digest")]
            if items:
                body.enrich(st, items, char_limit=900)
                # 构造 curate 需要的结构
                entries, pool = [], []
                for it in items:
                    pool.append({"body_text": it.get("body_text", ""),
                                 "summary_raw": it.get("summary", "")})
                    entries.append({"_pool_idx": len(pool) - 1,
                                    "title": it["title"], "source": it.get("source", "")})
                curate._digests(st, lang, entries, pool)
                for e, it in zip(entries, items):
                    it["digest"] = e.get("digest", "")
                changed = True
            for it in day.get(lang, []):
                if it.pop("excerpt", None) is not None:
                    changed = True
                it.pop("body_text", None)
        if changed:
            f.write_text(json.dumps(day, ensure_ascii=False, indent=2), encoding="utf-8")
            got = sum(1 for lang in ("zh", "en") for it in day.get(lang, []) if it.get("digest"))
            print(f"{day['date']}: digest {got} 条")


if __name__ == "__main__":
    sys.exit(main())
