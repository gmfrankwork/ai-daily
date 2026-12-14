from __future__ import annotations

import json
import re

import httpx

from . import body, config
from .rank import jaccard, tokens

RULES = """筛选标准（按重要性权衡）：
1. 事件影响力：头部公司/模型的重大发布、能力突破、重大政策与监管、关键产业变化
2. 跨源共识：被多家独立媒体报道的优先（候选里标了报道家数）
3. 新鲜度：优先 24 小时内
4. 排除：早报/晚报/盘点/汇总类合集、纯融资小新闻、招聘、课程与活动广告、观点软文、
   与 AI 无实质关系的财经或硬件消息

相关性（硬规则）：
- 对每条候选做一次测试：**把"AI"这个角度拿掉，这条新闻还成立吗？**
  如果还成立（比如短剧/电商的运营数据、行业会议通稿、地方产业活动、硬件销量），
  说明 AI 只是顺带提及，**排除**。
- 排除：行业会议/论坛/峰会的通稿报道、活动预告与回顾、政府产业活动、企业公关稿、
  非 AI 核心业务的业绩数据。

去重（硬规则）：
- **同一事件最多占 1 个名额**。多家媒体从不同角度报道同一件事，算一个事件。
- 发现候选里同一事件有多条时，选信息最全的那条，**然后从候选里挑别的事件填满名额**。
- 榜单的价值在于"今天发生了 10 件事"，不是"1 件事被 5 家媒体报道"。

写作要求（硬约束）：
- summary 是「汇总内容」，80–140 字，写成一段连贯的话（不是一句）：
  说清 谁 + 做了什么 + 关键数字或结果。**必须让完全不了解这个领域的人看懂核心概念**：
  出现专有名词（架构名/模型名/缩写）时，紧跟不超过 14 个字的功能解释，
  或者干脆不用名词、直接描述它"能干什么"。
  反例：介绍正在探索的 Super-agent 架构 ← 只有名词，读者不知道是什么
  正例：设想一种常驻在线的 AI 助手——能同时推进多件事，没人点名时也会自己发现 bug 并提交修复
  反例：发布 VLA 模型
  正例：发布能看懂屏幕、直接操控鼠标键盘的视觉-动作模型
- kind 标注这条新闻的**形态**，从下列取值中选一个（这决定读者会不会误判）：
  产品发布 / 模型发布 / 技术文章 / 开源项目 / 融资并购 / 政策监管 / 诉讼 / 行业数据 / 观点评论 / 其他
- 如果标题有营销夸张（"重磅""炸裂""颠覆"），summary 必须以事实校准形态，
  例如"实为一篇技术文章"。
- who 写"为什么重要"，20 字以内，说清影响对象。
- 不得编造候选材料中没有的事实、数字或引述。

严格只输出 JSON，不要 markdown 代码块，不要任何解释：
{{"picks": [{{"id": 3, "kind": "技术文章", "summary": "...", "why": "..."}}]}}"""

SYSTEM = {
    "zh": "你是中文 AI 行业日报的主编。读者是关注 AI 落地的中文从业者。\n"
          "从候选清单中挑出最重要的 {pick} 条并按重要性排序。\n"
          "summary 与 why 都用中文。\n" + RULES,
    "en": "You are the editor of an English-language daily AI briefing for practitioners.\n"
          "Pick the {pick} most important stories from the candidate list and rank them.\n"
          "Write both summary and why in English. Keep summary under 30 words, why under 15 words.\n"
          + RULES.replace("中文", "Chinese").replace("20 字以内", "under 15 words"),
}


def _candidates(scored, lang, n, per_source=4):
    """带源多样性上限的候选池：避免单一媒体刷榜。"""
    pool, counts = [], {}
    for s in scored:
        if s["lang"] != lang:
            continue
        if counts.get(s["source"], 0) >= per_source:
            continue
        counts[s["source"]] = counts.get(s["source"], 0) + 1
        pool.append(s)
        if len(pool) >= n:
            break

    lines = []
    for i, s in enumerate(pool):
        lines.append(
            f"[{i}] {s['title']}\n"
            f"    来源: {s['source']} | 共 {s['cross_count']} 家报道 | 分数 {s['score']}\n"
            f"    原文摘要: {s['summary_raw'][:200] or '(无)'}\n"
            f"    正文节选: {s.get('body_text', '')[:600] or '(抓取失败)'}"
        )
    return pool, "\n".join(lines)


def _candidates_enriched(pool):
    lines = []
    for i, s in enumerate(pool):
        lines.append(
            f"[{i}] {s['title']}\n"
            f"    来源: {s['source']} | 共 {s['cross_count']} 家报道\n"
            f"    原文摘要: {s['summary_raw'][:200] or '(无)'}\n"
            f"    正文节选: {s.get('body_text', '')[:600] or '(抓取失败)'}"
        )
    return pool, "\n".join(lines)


def _call_llm(settings, lang, prompt, system=None):
    cfg = settings.llm
    key = config.api_key(settings)
    if not key:
        raise RuntimeError("未配置 LLM API Key")
    resp = httpx.post(
        cfg["base_url"].rstrip("/") + "/chat/completions",
        headers={"Authorization": f"Bearer {key}", "Content-Type": "application/json"},
        json={
            "model": cfg["model"],
            "temperature": cfg.get("temperature", 0.2),
            "messages": [
                {"role": "system",
                 "content": system or SYSTEM[lang].format(pick=cfg["pick"])},
                {"role": "user", "content": prompt},
            ],
        },
        timeout=180,
    )
    resp.raise_for_status()
    return resp.json()["choices"][0]["message"]["content"]


NUM_RE = re.compile(r"\d+(?:\.\d+)?%?")
WORD_RE = re.compile(r"[a-zA-Z]{3,}")


def _cjk_bigrams(text):
    chars = re.sub(r"[^\u4e00-\u9fff]", "", text)
    return {chars[i : i + 2] for i in range(len(chars) - 1)}


def is_weak_summary(title: str, summary: str) -> bool:
    """判定摘要是否只是复述标题：新鲜词汇为零 且 中文二元组高度重合。"""
    if not summary or len(summary) < 12:
        return True
    fresh = (set(NUM_RE.findall(summary)) - set(NUM_RE.findall(title))) | \
            (set(w.lower() for w in WORD_RE.findall(summary)) - set(w.lower() for w in WORD_RE.findall(title)))
    if fresh:
        return False
    a, b = _cjk_bigrams(title), _cjk_bigrams(summary)
    if not a or not b:
        return False
    overlap = len(a & b) / min(len(a), len(b))
    return overlap >= 0.5


CORE_SYSTEM = {
    "zh": "你为 AI 日报写「核心摘要」：把原文的核心内容完整讲清楚，读者读完这一段就不用再点原文。\n"
          "要求：\n"
          "0. **开头直接进入细节**。禁止用「XX 团队发表/发布/宣布…」这类与已有摘要重复的句式起头，"
          "也不要换句话重说摘要——第一句就要给出摘要里没有的信息（机制、数字、背景或约束）\n"
          "1. 200–320 字，写成连贯的一到两段，不要用列表\n"
          "2. 内容顺序：这是什么（形态）/ 关键事实与数字 / 各方说法或技术机制 / 已知的限制或后续\n"
          "3. **必须用自己的话改写，不得照抄原文长句**（词组、专有名词、数字可以照用）\n"
          "4. 禁止评价性判断（不写「意义重大」「值得关注」「标志着」）\n"
          "5. 禁止编造：材料里没有的数字、机构、结论一律不写；材料不足就写短一点，不要凑字数\n"
          "6. 出现专有名词时给一句不超过 14 字的功能解释，让外行也能懂\n"
          "严格只输出 JSON：{{\"picks\": [{{\"id\": 0, \"core\": \"...\"}}]}}",
    "en": "You write the 'core summary' for an AI daily briefing: enough that the reader need not open "
          "the source.\n"
          "Rules:\n"
          "1. 120–190 words, one or two flowing paragraphs — no bullet lists\n"
          "2. Order: key facts and figures / who says what or how it works / known limits or next steps\n"
          "0. **Skip the opening restatement.** Do not begin by repeating what the headline or summary "
          "already says — start with a detail they lack\n"
          "3. **Paraphrase in your own words — do not copy long sentences from the source**\n"
          "4. No evaluative language\n"
          "5. Never invent numbers, orgs, or claims; if material is thin, write less\n"
          "6. Explain any jargon in a short clause\n"
          "Output JSON only: {{\"picks\": [{{\"id\": 0, \"core\": \"...\"}}]}}",
}

POINTS_SYSTEM = {
    "zh": "你为 AI 日报写「核心要点」：3–4 条要点，读者展开后扫一眼就够。\n"
          "各条分工（尽量覆盖不同侧面）：\n"
          "  ① 具体机制或关键技术细节（怎么做、什么参数、什么架构）\n"
          "  ② 关键数字（规模、价格、时长、版本号）\n"
          "  ③ 时间表或落地节奏（什么时候可用、分几批）\n"
          "  ④ 限制、例外或未定事项（哪些还不具备、受什么约束）\n"
          "规则：\n"
          "1. 每条 25–45 字，一句话一条，句末不加句号也可以\n"
          "2. 严禁复述「已有摘要」里说过的内容——每条都必须是摘要没提的新信息\n"
          "3. 禁止评价性判断（不写「标志性」「意味着」「值得关注」）\n"
          "4. 禁止编造：材料里没有的数字、机构、结论一律不写；不确定的数字整条不用数字\n"
          "5. 目标 3–4 条；材料确实不足时给 2 条，不要凑数也不要空着\n"
          "严格只输出 JSON：{{\"picks\": [{{\"id\": 0, \"points\": [\"\", \"\", \"\"]}}]}}",
    "en": "You write a 3–4 bullet 'points card' for an AI daily briefing so readers need not open "
          "the source. Cover different facets:\n"
          "  1) concrete mechanism or key figures (how, how big, what parameters)\n"
          "  2) background or cause (what the situation was before, why now)\n"
          "  3) shipped outcome, or a concrete timeline\n"
          "  4) limits, exceptions, or what is still undecided\n"
          "Rules:\n"
          "1. 18–32 words each; pack specifics — numbers, version strings, orgs, dates\n"
          "2. Never restate the headline or the existing summary — every bullet adds new info\n"
          "3. No evaluative language\n"
          "4. Never invent numbers, orgs, or claims; drop the number rather than guess\n"
          "5. Aim for 3–4 bullets; if material is thin give 2 — never pad, never leave empty\n"
          "Output JSON only: {{\"picks\": [{{\"id\": 0, \"points\": [\"\", \"\", \"\"]}}]}}",
}

NUM_RE2 = re.compile(r"\d+(?:[.,]\d+)?")


def _nums(text):
    return {n.replace(",", "") for n in NUM_RE2.findall(text or "")}


FILLER = ("no further detail", "no additional detail", "not specified", "unclear",
          "未提供更多", "暂无更多", "无法确定", "未披露更多",
          "原文缺失", "原文为空", "无法核实", "无法确认", "材料不足", "仅标题",
          "未说明具体", "未提及", "细节不明", "missing source", "source unavailable",
          "cannot be verified", "details are unknown", "the page fail")


def _strip_dup_lead(core, summary):
    """去掉 core 开头与摘要重复的句子（连续 8 字以上的重叠即视为复述）。"""
    if not core or not summary:
        return core
    parts = re.split(r"(?<=[。！？；])", core)
    while parts:
        head = parts[0].strip()
        if len(head) < 12:
            break
        grams = {head[i:i + 8] for i in range(max(len(head) - 7, 1))}
        if any(g in summary for g in grams):
            parts = parts[1:]
        else:
            break
    out = "".join(parts).strip()
    return out if len(out) >= 100 else core


def _overlap(a, b):
    """字符二元组重合度，用于判断"换个说法重复"。"""
    A, B = _cjk_bigrams(a), _cjk_bigrams(b)
    if not A or not B:
        return 0.0
    return len(A & B) / min(len(A), len(B))


def _wrong_lang(lang, text):
    if not text:
        return False
    cjk = sum(1 for ch in text if "\u4e00" <= ch <= "\u9fff")
    if lang == "en":
        return cjk / max(len(text), 1) > 0.15
    return False


def _is_filler(text):
    low = (text or "").lower()
    return any(f in low for f in FILLER) or len(text or "") < 30


def _digests(settings, lang, entries, pool):
    """为每条写事实转述，并校验数字必须出自原文（防编造）。"""
    def run(targets, corrective=None):
        lines = []
        for i in targets:
            e = entries[i]
            body = pool[e["_pool_idx"]].get("body_text", "")[:1800]
            summ = e.get("summary") or pool[e["_pool_idx"]].get("summary_raw", "")
            lines.append(f"[{i}] 标题: {e['title']}\n"
                         f"    已有摘要(不要重复): {summ[:160]}\n"
                         f"    原文: {body or pool[e['_pool_idx']].get('summary_raw', '')[:900]}")
        prompt = "\n".join(lines)
        if corrective:
            prompt = corrective + "\n\n" + prompt
        raw = _call_llm(settings, lang, prompt, system=POINTS_SYSTEM[lang])
        out = {}
        for p in _parse_json(raw).get("picks", []):
            try:
                i = int(p.get("id", -1))
            except (TypeError, ValueError):
                continue
            if 0 <= i < len(entries):
                pts = [str(x).strip() for x in (p.get("points") or []) if str(x).strip()]
                out[i] = [x[:95] for x in pts[:4]]
        return out

    idxs = list(range(len(entries)))
    try:
        got = run(idxs)
    except Exception as exc:
        print(f"  ! {lang} 转述生成失败: {exc}")
        return 0

    # 数字校验：转述里的数字必须能在原文中找到
    bad = []
    for i, pts in got.items():
        src = (pool[entries[i]["_pool_idx"]].get("body_text", "") +
               pool[entries[i]["_pool_idx"]].get("summary_raw", ""))
        summ = entries[i].get("summary") or ""
        kept = [p for p in pts
                if not _is_filler(p) and not _wrong_lang(lang, p)
                and not (_nums(p) - _nums(src))
                and _overlap(p, summ) < 0.72
                and p.strip("。！？") not in summ]
        if not kept:
            bad.append(i)
        else:
            entries[i]["points"] = kept

    if bad:
        print(f"  · {lang} 数字校验未过 {len(bad)} 条，重写一次")
        detail = []
        for i in bad:
            src = (pool[entries[i]["_pool_idx"]].get("body_text", "") +
                   pool[entries[i]["_pool_idx"]].get("summary_raw", ""))
            missing = "、".join(sorted(_nums(" ".join(got.get(i, []))) - _nums(src))[:5])
            detail.append(f"[{i}] 原文里没有这些数字：{missing}。请重写，确保每个数字都出自原文，"
                          f"不确定就整段不用数字。")
        try:
            fixed = run(bad, corrective="\n".join(detail))
            for i, pts in fixed.items():
                src = (pool[entries[i]["_pool_idx"]].get("body_text", "") +
                       pool[entries[i]["_pool_idx"]].get("summary_raw", ""))
                summ = entries[i].get("summary") or ""
                kept = [p for p in pts
                        if not _is_filler(p) and not _wrong_lang(lang, p)
                        and not (_nums(p) - _nums(src))
                        and _overlap(p, summ) < 0.72
                and p.strip("。！？") not in summ]
                if kept:
                    entries[i]["points"] = kept
        except Exception as exc:
            print(f"  ! {lang} 重写失败: {exc}")

    ok = sum(1 for e in entries if e.get("points"))
    return ok


REVISE = {
    "zh": "你是中文 AI 日报的终审编辑。逐条检查下面每条 summary 是否只是复述标题。\n"
          "只重写「复述标题」的那些：必须补上标题里没有的具体信息（数字、机构名、产品名、明确结论）；"
          "材料确实不够就把 summary 返成空字符串 \"\"。\n"
          "**没有问题的条目必须原样返回，一个字都不要改。**\n"
          "严格只输出 JSON：{{\"picks\": [{{\"id\": 0, \"summary\": \"...\"}}]}}（包含全部条目）",
    "en": "You are the final editor of an English AI briefing. Check each summary for restating its title.\n"
          "Rewrite ONLY the ones that restate the title: add specifics the title lacks (numbers, orgs, "
          "product names, concrete conclusions); if the material truly has nothing more, return an empty "
          "string for summary.\n"
          "**Return every other entry byte-for-byte unchanged.**\n"
          "Output JSON only: {{\"picks\": [{{\"id\": 0, \"summary\": \"...\"}}]}} (all entries)",
}


BOILERPLATE = ("原文未提供更多细节", "the source provides no further detail",
               "no further detail", "未提供更多细节")


def _revise(settings, lang, entries, targets):
    """二次审稿：只针对 targets 里下标（疑似复述标题）做定向重写。"""
    lines = []
    for i in targets:
        e = entries[i]
        lines.append(f"[{i}] 标题: {e['title']}\n    摘要: {e['summary']}")
    prompt = "\n".join(lines)
    picked = _parse_json(_call_llm(settings, lang, prompt, system=REVISE[lang])).get("picks", [])
    changed = 0
    for p in picked:
        try:
            i = int(p.get("id", -1))
        except (TypeError, ValueError):
            continue
        new = (p.get("summary") or "").strip()[:220]
        if i not in targets:
            continue
        # 空字符串 = 模型承认材料不足，宁可留白也不要套话
        if new.lower().startswith(BOILERPLATE) or any(b in new for b in BOILERPLATE):
            new = ""
        if new != entries[i]["summary"]:
            entries[i]["summary"] = new
            changed += 1
    return changed


def _parse_json(text: str):
    text = re.sub(r"^```(?:json)?|```$", "", text.strip(), flags=re.MULTILINE).strip()
    start, end = text.find("{"), text.rfind("}")
    if start == -1 or end == -1:
        raise ValueError("响应中没有 JSON")
    return json.loads(text[start : end + 1])


def _count_dupes(entries, threshold=0.34):
    """粗查最终榜单里是否还有同一事件的重复条目（标题词集重合度）。"""
    groups = 0
    for i in range(len(entries)):
        for j in range(i + 1, len(entries)):
            a = tokens(entries[i]["title"], "en" if entries[i].get("llm") else "en")
            b = tokens(entries[j]["title"], "en")
            if jaccard(a, b) >= threshold:
                groups += 1
    return groups


def _fallback(pool, pick):
    return [
        {
            "rank": i + 1,
            "title": s["title"],
            "url": s["url"],
            "source": s["source"],
            "dup_sources": s["dup_sources"],
            "cross_count": s["cross_count"],
            "summary": s["summary_raw"][:120],
            "why": "",
            "score": s["score"],
            "llm": False,
        }
        for i, s in enumerate(pool[:pick])
    ]


def curate(settings, scored) -> dict:
    cfg = settings.llm
    out, mode = {}, "llm"

    for lang in ("zh", "en"):
        pool, listing = _candidates(scored, lang, cfg["candidates"])
        if not pool:
            out[lang] = []
            continue
        if cfg.get("enrich_bodies", True):
            got = body.enrich(settings, pool, cfg.get("body_chars", 600))
            print(f"  · {lang} 正文抓取 {got}/{len(pool)} 篇")
            pool, listing = _candidates_enriched(pool)
        if not cfg.get("enabled") or not config.api_key(settings):
            mode = "heuristic"
            out[lang] = _fallback(pool, cfg["pick"])
            continue
        try:
            picked = _parse_json(_call_llm(settings, lang, listing)).get("picks", [])
            entries = []
            for i, p in enumerate(picked[: cfg["pick"]]):
                try:
                    idx = int(p.get("id", -1))
                except (TypeError, ValueError):
                    continue
                if not (0 <= idx < len(pool)):
                    continue
                s = pool[idx]
                entries.append({
                    "_pool_idx": idx,
                    "rank": i + 1,
                    "title": s["title"],
                    "url": s["url"],
                    "source": s["source"],
                    "dup_sources": s["dup_sources"],
                    "cross_count": s["cross_count"],
                    "kind": (p.get("kind") or "").strip()[:12],
                    "summary": (p.get("summary") or "").strip()[:160],
                    "why": (p.get("why") or "").strip()[:120],
                    "score": s["score"],
                    "llm": True,
                })
            if not entries:
                raise ValueError("模型没有返回有效条目")

            targets = [i for i, e in enumerate(entries)
                       if is_weak_summary(e["title"], e["summary"])]
            try:
                changed = _revise(settings, lang, entries, targets) if targets else 0
                print(f"  · {lang} 终审：疑似复述 {len(targets)} 条，改写 {changed} 条")
            except Exception as exc:
                print(f"  ! {lang} 终审失败，保留原摘要: {exc}")
            got = _digests(settings, lang, entries, pool)
            print(f"  · {lang} 核心要点 {got}/{len(entries)} 条（已过数字校验）")

            for e in entries:
                e.pop("_pool_idx", None)
            dupes = _count_dupes(entries)
            if dupes:
                print(f"  ! {lang} 可能有 {dupes} 组同事件重复，可考虑调 prompt 或人工删")
            out[lang] = entries
        except Exception as exc:
            print(f"  ! {lang} 策展失败，降级为按分排序: {exc}")
            mode = "heuristic"
            out[lang] = _fallback(pool, cfg["pick"])

    out["mode"] = mode
    return out