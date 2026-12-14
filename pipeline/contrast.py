"""中英视角差异：找出同一事件在中英文榜上的不同讲法。"""
from __future__ import annotations

import json

from . import config

SYSTEM = {
    "zh": "你在做一件事：找出「同一事件，中英文报道讲法不同」的配对。\n"
          "输入是今天中文榜 10 条和英文榜 10 条（标题 + 一句话摘要）。\n"
          "任务：\n"
          "1. 找出确实在讲**同一件事**的中英配对（没有就返回空数组，不要硬凑）\n"
          "   - 判定标准：两侧必须指向同一个具体事件（同一份文件/同一次发布/同一项裁决/同一组数据）\n"
          "   - **仅公司相同、主题不同不算**（例如「Anthropic 取消面试」与「Anthropic 招股」是两件事）\n"
          "   - 每条中文、每条英文最多只能出现在一组配对里，不要重复使用\n"
          "   - 宁缺勿滥：一天最多 2 组，0 组也很正常\n"
          "2. 对每个配对，各写一句 20–40 字的「各自讲法」，点出各自强调的角度\n"
          "3. 再写一句 25–45 字的「差异说明」，说清这种不同说明了什么\n"
          "只输出 JSON：{{\"pairs\": [{{\"zh\": 0, \"en\": 0, \"zh_view\": \"...\", "
          "\"en_view\": \"...\", \"insight\": \"...\"}}]}}",
}

ZH_VIEW_HINT = "中文侧侧重"
EN_VIEW_HINT = "英文侧侧重"


def find_pairs(settings, day):
    zh, en = day.get("zh") or [], day.get("en") or []
    if not zh or not en:
        return []

    def block(items, label):
        out = []
        for i, it in enumerate(items):
            out.append(f"[{i}] {it['title']}\n    摘要: {(it.get('summary') or '')[:110]}"
                       f"\n    来源: {it.get('source', '')}")
        return f"## {label}\n" + "\n".join(out)

    prompt = block(zh, "中文榜") + "\n\n" + block(en, "英文榜")
    try:
        from .curate import _call_llm, _parse_json
        raw = _call_llm(settings, "zh", prompt, system=SYSTEM["zh"])
        pairs = _parse_json(raw).get("pairs", [])
    except Exception as exc:
        print(f"  ! 视角差异生成失败: {exc}")
        return []

    out, used_z, used_e = [], set(), set()
    for p in pairs[:3]:
        try:
            zi, ei = int(p.get("zh", -1)), int(p.get("en", -1))
        except (TypeError, ValueError):
            continue
        if not (0 <= zi < len(zh) and 0 <= ei < len(en)):
            continue
        if zi in used_z or ei in used_e:
            continue
        insight = (p.get("insight") or "")
        # 模型自己都说"主题不同"的，直接丢弃
        if any(k in insight for k in ("主题不同", "并非同一", "不完全相同", "different topics")):
            continue
        used_z.add(zi); used_e.add(ei)
        z, e = zh[zi], en[ei]
        out.append({
            "zh": {"title": z["title"], "url": z["url"], "source": z.get("source", "")},
            "en": {"title": e["title"], "url": e["url"], "source": e.get("source", "")},
            "zh_view": (p.get("zh_view") or "").strip()[:120],
            "en_view": (p.get("en_view") or "").strip()[:120],
            "insight": (p.get("insight") or "").strip()[:140],
        })
    return out