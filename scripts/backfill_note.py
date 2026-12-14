"""为已发布期次补「编辑导语」（手写优先，没有则自动生成）。"""
import json
import sys

from pipeline import config, editorial


def main():
    st = config.load()
    for f in sorted(st.daily_dir.glob("*.json")):
        day = json.loads(f.read_text(encoding="utf-8"))
        manual = st.daily_dir.parent / "notes" / f"{day['date']}.md"
        if manual.exists():
            day["editor_note"] = manual.read_text(encoding="utf-8").strip()[:300]
            day["editor_note_auto"] = False
        else:
            day["editor_note"] = editorial.build(st, day)
            day["editor_note_auto"] = True
        f.write_text(json.dumps(day, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"{day['date']}: {day['editor_note'][:60]}")


if __name__ == "__main__":
    sys.exit(main())
