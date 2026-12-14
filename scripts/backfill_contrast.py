"""为已发布期次补「中英视角差异」与导语字段。"""
import json
import sys

from pipeline import config, contrast


def main():
    st = config.load()
    config.DATA_DIR.joinpath("notes").mkdir(parents=True, exist_ok=True)
    for f in sorted(st.daily_dir.glob("*.json")):
        day = json.loads(f.read_text(encoding="utf-8"))
        pairs = contrast.find_pairs(st, day)
        day["contrast"] = pairs
        note = config.DATA_DIR / "notes" / f"{day['date']}.md"
        day["editor_note"] = note.read_text(encoding="utf-8").strip()[:300] if note.exists() else ""
        f.write_text(json.dumps(day, ensure_ascii=False, indent=2), encoding="utf-8")
        print(f"{day['date']}: {len(pairs)} 组配对")


if __name__ == "__main__":
    sys.exit(main())
