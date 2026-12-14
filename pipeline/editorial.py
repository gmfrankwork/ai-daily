"""编辑导语：每天一句话，说清这一期有什么值得注意的整体特征。"""
from __future__ import annotations

SYSTEM = {
    "zh": "你是这份 AI 日报的编辑。读完今天的两份榜单，用 1–2 句话（50–90 字）写「编辑导语」。\n"
          "要求：\n"
          "1. 说的是**今天整体的特征**，不是某条新闻的复述\n"
          "2. 必须基于具体观察，可选角度：\n"
          "   - 中英两边是否在讲同一件事（重叠 / 完全错位）\n"
          "   - 主题集中在哪（模型发布密集 / 全是监管诉讼 / 全是资本动作）\n"
          "   - 有没有异常信号（某公司一天占好几条、出现少见的话题）\n"
          "3. 语气克制，像一个每天读完全部条目的人在说话；不要用「本期」「综上」「值得关注」\n"
          "4. 不要编造条目里没有的信息\n"
          "只输出一句话（或两句），不要加引号、不要加标题。",
    "en": "You are the editor of this AI briefing. Write a 1–2 sentence editorial note (30–55 words) "
          "about what stands out in today's edition as a whole.\n"
          "Rules: describe the overall shape, not any single story; ground it in specifics "
          "(overlap between the Chinese and English lists, which themes dominate, outliers); "
          "restrained tone; no filler like 'this issue', 'in summary'. "
          "Output only the sentence(s).",
}


def build(settings, day):
    zh, en = day.get("zh") or [], day.get("en") or []
    if not zh and not en:
        return ""

    def lines(items, label, n=10):
        out = [f"## {label}"]
        for it in items[:n]:
            out.append(f"- [{it.get('kind') or '—'}] {it['title']}")
        return "\n".join(out)

    kinds = {}
    for it in zh + en:
        if it.get("kind"):
            kinds[it["kind"]] = kinds.get(it["kind"], 0) + 1
    kind_line = "、".join(f"{k}×{v}" for k, v in sorted(kinds.items(), key=lambda x: -x[1]))
    pairs = day.get("contrast") or []
    overlap = ("中英有 %d 组报道同一事件" % len(pairs)) if pairs else "中英榜单没有共同事件"

    prompt = (f"日期：{day.get('date')}\n"
              f"形态分布：{kind_line}\n"
              f"跨语言重叠：{overlap}\n\n"
              + lines(zh, "中文榜") + "\n\n" + lines(en, "英文榜"))

    try:
        from .curate import _call_llm
        text = _call_llm(settings, "zh", prompt, system=SYSTEM["zh"])
        text = text.strip().strip('"').strip("「」").replace("\n", " ")
        return text[:200]
    except Exception as exc:
        print(f"  ! 导语生成失败: {exc}")
        return ""