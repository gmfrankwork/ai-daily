"""把缺 summary/points 的条目补全（重抓正文 + 重写）。"""
import json
import sys

from pipeline import body, config, curate
from scripts.reprocess import process


def main():
    st = config.load()
    for f in sorted(st.daily_dir.glob("*.json")):
        day = json.loads(f.read_text(encoding="utf-8"))
        for lang in ("zh", "en"):
            items = [it for it in day.get(lang, [])
                     if not it.get("summary") or not it.get("points")]
            if not items:
                continue
            for it in items:
                p = body._cache_path(it["url"])
                if p.exists():
                    p.unlink()
            body.enrich(st, items, char_limit=1600)
            n = process(st, lang, items)
            f.write_text(json.dumps(day, ensure_ascii=False, indent=2), encoding="utf-8")
            print(f"{day['date']} {lang}: 补齐 {n}/{len(items)}")


if __name__ == "__main__":
    sys.exit(main())
