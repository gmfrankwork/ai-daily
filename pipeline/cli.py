from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

from . import collect as collect_mod
from . import config, contrast as contrast_mod, curate as curate_mod, editorial as editorial_mod, papers as papers_mod, rank as rank_mod, render


def _today(settings) -> str:
    return datetime.now(timezone(timedelta(hours=settings.site["timezone_offset"]))).strftime("%Y-%m-%d")


def _print_report(payload):
    rows = payload["report"]
    print(f"\n{'源':<18}{'语言':<6}{'抓取':>6}{'保留':>6}  状态")
    print("-" * 62)
    for r in rows:
        status = "ok" if r["ok"] else f"FAIL {r['error'][:34]}"
        print(f"{r['name']:<18}{r['lang']:<6}{r['fetched']:>6}{r['kept']:>6}  {status}")
    total_zh = sum(r["kept"] for r in rows if r["lang"] == "zh")
    total_en = sum(r["kept"] for r in rows if r["lang"] == "en")
    ok = sum(1 for r in rows if r["ok"])
    print("-" * 62)
    print(f"源 {ok}/{len(rows)} 可用 · 中文 {total_zh} 条 · 英文 {total_en} 条")


def _read_note(settings, date):
    """人写导语：放在 data/notes/<date>.md，有就渲染，没有就留空。"""
    path = config.DATA_DIR / "notes" / f"{date}.md"
    if path.exists():
        return path.read_text(encoding="utf-8").strip()[:300]
    return ""


def cmd_fetch(args):
    settings = config.load()
    print("▶ 抓取中…")
    payload = collect_mod.collect(settings)
    path = collect_mod.save_raw(settings, payload)
    _print_report(payload)
    print(f"\n原始数据: {path}")
    return 0


def cmd_build(args):
    settings = config.load()
    t0 = time.time()
    print("▶ [1/4] 抓取")
    payload = collect_mod.collect(settings)
    collect_mod.save_raw(settings, payload)
    _print_report(payload)

    print("\n▶ [2/4] 聚合去重 + 打分")
    scored = rank_mod.rank(payload["items"], settings)
    zh = sum(1 for s in scored if s["lang"] == "zh")
    en = sum(1 for s in scored if s["lang"] == "en")
    merged = len(payload["items"]) - len(scored)
    print(f"  {len(payload['items'])} 条 → {len(scored)} 个事件（合并 {merged} 条重复）· 中文 {zh} / 英文 {en}")

    print("\n▶ [3/4] 策展（LLM 挑选 + 写摘要）")
    result = curate_mod.curate(settings, scored)
    print(f"  中文 {len(result['zh'])} 条 · 英文 {len(result['en'])} 条 · 模式 {result['mode']}")

    pf_picks = []
    if (settings.get("papers") or {}).get("enabled"):
        print("\n▶ [3b/4] 论文精选")
        pf = papers_mod.fetch(settings)
        pf_picks = papers_mod.curate(settings, pf)
        print(f"  候选 {len(pf)} 篇 → 精选 {len(pf_picks)} 篇")

    print("\n▶ [3c/4] 中英视角差异 + 编辑导语")
    pairs = contrast_mod.find_pairs(settings, {"zh": result["zh"], "en": result["en"]})
    print(f"  找到 {len(pairs)} 组跨语言同事件")

    date = args.date or _today(settings)
    day = {
        "date": date,
        "status": "draft",
        "generated_at": datetime.now(timezone.utc).isoformat(),
        "mode": result["mode"],
        "zh": result["zh"],
        "en": result["en"],
        "papers": pf_picks,
        "contrast": pairs,
        # 手写导语优先；没有就用自动生成的
        "editor_note": (_read_note(settings, date)
                        or editorial_mod.build(settings, {"zh": result["zh"], "en": result["en"],
                                                          "contrast": pairs, "date": date})),
        "editor_note_auto": not bool(_read_note(settings, date)),
        "candidate_count": len(scored),
    }
    settings.daily_dir.mkdir(parents=True, exist_ok=True)
    path = settings.daily_dir / f"{date}.json"
    if path.exists():
        old = json.loads(path.read_text(encoding="utf-8"))
        if old.get("status") == "published" and not args.force:
            print(f"\n! {date} 已发布，拒绝覆盖（否则已上线的日期会从归档里消失）。")
            print("  确认要重做这一天，加 --force；或改用 --date 指定别的日期。")
            return 1
    path.write_text(json.dumps(day, ensure_ascii=False, indent=2), encoding="utf-8")

    print("\n▶ [4/4] 渲染草稿预览")
    preview_path = render.preview(settings, day)
    print(f"  数据: {path}")
    print(f"  预览: {preview_path}")
    print(f"\n耗时 {time.time() - t0:.1f}s")
    zh_n, en_n = len(day["zh"]), len(day["en"])
    if zh_n < 5 or en_n < 5:
        print(f"\n! 内容不足（中文 {zh_n} / 英文 {en_n}，门槛 5 条），拒绝发布。")
        print("  线上保留上一期。排查方法：看上面的源报表，多半是网络/代理导致大面积抓取失败。")
        print(f"  草稿已保留：{path}")
        return 2

    auto = args.publish or (settings.publish or {}).get("auto", False)
    if auto:
        print("\n▶ 自动发布（publish.auto = true）")
        day["status"] = "published"
        day["published_at"] = datetime.now(timezone.utc).isoformat()
        path.write_text(json.dumps(day, ensure_ascii=False, indent=2), encoding="utf-8")
        info = render.build(settings)
        print(f"  站点已构建：{info['days']} 期，最新 {info['latest']}")
        wr = (settings.publish.get("wrangler") or {})
        if wr.get("enabled"):
            _wrangler_deploy(settings, wr)
        print(f"  线上地址：{settings.site.get('base_url', '')}")
        print("  如需修改：改 data/daily/%s.json 后重跑 publish --yes" % date)
        return 0

    print("\n下一步：在浏览器打开预览 → 用编辑数据文件增删条目 → 满意后执行")
    print(f"  uv run python -m pipeline publish --date {date}")
    return 0


def cmd_publish(args):
    settings = config.load()
    pf_picks = []
    if (settings.get("papers") or {}).get("enabled"):
        print("\n▶ [3b/4] 论文精选")
        pf = papers_mod.fetch(settings)
        pf_picks = papers_mod.curate(settings, pf)
        print(f"  候选 {len(pf)} 篇 → 精选 {len(pf_picks)} 篇")

    date = args.date or _today(settings)
    path = settings.daily_dir / f"{date}.json"
    if not path.exists():
        print(f"没有 {date} 的草稿，先运行: python -m pipeline build")
        return 1
    day = json.loads(path.read_text(encoding="utf-8"))
    if not (day["zh"] or day["en"]):
        print("草稿里没有条目，拒绝发布。")
        return 1
    if day.get("status") != "published":
        if not args.yes:
            print(f"将发布 {date}：中文 {len(day['zh'])} 条，英文 {len(day['en'])} 条")
            try:
                ans = input("确认发布? [y/N] ").strip().lower()
            except EOFError:
                print("非交互环境无法确认，请加 --yes 重跑：")
                print(f"  uv run python -m pipeline publish --date {date} --yes")
                return 1
            if ans not in ("y", "yes"):
                print("已取消。")
                return 1
        day["status"] = "published"
        day["published_at"] = datetime.now(timezone.utc).isoformat()
        path.write_text(json.dumps(day, ensure_ascii=False, indent=2), encoding="utf-8")

    info = render.build(settings)
    print(f"▶ 站点已构建：{info['days']} 期，最新 {info['latest']}")

    if args.no_push:
        print("▶ --no-push：跳过部署。本地文件在 site/ 目录。")
        return 0

    wr = (settings.publish.get("wrangler") or {})
    if wr.get("enabled"):
        _wrangler_deploy(settings, wr)
    elif settings.publish.get("git_push"):
        _git_push(settings)
    else:
        print("▶ 未开启部署。本地文件在 site/ 目录。")
        print("  直传（无需 GitHub）：config/settings.yaml → publish.wrangler.enabled: true")
    return 0


def _wrangler_deploy(settings, wr):
    """wrangler pages deploy：不走 GitHub，直接把 site/ 上传到 Cloudflare Pages。"""
    # 锁定版本：wrangler@latest 曾因上游依赖缺失（miniflare beta 未发布）导致部署失败
    ver = wr.get("version") or "4.152.0"
    cmd = ["npx", "--yes", f"wrangler@{ver}", "pages", "deploy", str(settings.site_dir),
           "--project-name", wr["project"], "--branch", wr.get("branch", "main"),
           "--commit-dirty=true"]
    print(f"  $ {' '.join(cmd)}")
    res = None
    for attempt in range(1, 4):
        res = subprocess.run(cmd, cwd=str(config.ROOT), capture_output=True, text=True)
        if res.returncode == 0:
            break
        out_try = (res.stdout or "") + (res.stderr or "")
        # 网络类失败（fetch failed / 连接超时）值得重试；配置类失败不必
        retryable = any(k in out_try for k in ("fetch failed", "ETIMEDOUT", "ECONNRESET",
                                               "connectivity issue", "ENOTFOUND"))
        print(f"  ! 第 {attempt} 次上传失败" + ("，30 秒后重试" if retryable and attempt < 3 else ""))
        if not retryable or attempt == 3:
            break
        time.sleep(30)

    out = ((res.stdout or "") + (res.stderr or "")) if res else ""
    print("\n".join(line for line in out.splitlines() if line.strip())[-1500:])
    if res.returncode != 0:
        print(f"! 上传失败（wrangler@{ver}）。常见原因：未登录、版本依赖断链、网络问题"
              "或未设置 CLOUDFLARE_API_TOKEN / CLOUDFLARE_ACCOUNT_ID")
    else:
        base = settings.site.get("base_url", "").rstrip("/")
        print(f"  ✓ 已上传 · 生产地址 {base}/" if base else "  ✓ 已上传")


def _git_push(settings):
    cfg = settings.publish
    cmds = [
        ["git", "add", "-A"],
        ["git", "commit", "-m", f"daily: {_today(settings)}"],
        ["git", "push", cfg["remote"], cfg["branch"]],
    ]
    for cmd in cmds:
        print(f"  $ {' '.join(cmd)}")
        res = subprocess.run(cmd, cwd=str(config.ROOT), capture_output=True, text=True)
        if res.returncode != 0 and "nothing to commit" not in (res.stdout + res.stderr):
            print(res.stdout, res.stderr)
            print("! 部署失败，请检查 git 状态")
            return
    print("  ✓ 已推送，Cloudflare Pages 将自动构建部署")


def cmd_serve(args):
    import http.server
    import functools
    settings = config.load()
    root = settings.site_dir if args.published else settings.site_dir / "_draft"
    handler = functools.partial(http.server.SimpleHTTPRequestHandler, directory=str(root))
    print(f"http://localhost:{args.port}/  (Ctrl+C 退出)")
    http.server.ThreadingHTTPServer(("127.0.0.1", args.port), handler).serve_forever()


def main(argv=None):
    p = argparse.ArgumentParser(prog="pipeline", description="AI 日报管线")
    sub = p.add_subparsers(dest="cmd", required=True)

    f = sub.add_parser("fetch", help="只抓取，检查源健康度")
    f.set_defaults(func=cmd_fetch)

    b = sub.add_parser("build", help="抓取→打分→策展→草稿预览")
    b.add_argument("--date")
    b.add_argument("--force", action="store_true", help="覆盖已发布的同日期草稿")
    b.add_argument("--publish", action="store_true", help="生成后直接构建并上传（无需人工确认）")
    b.set_defaults(func=cmd_build)

    pub = sub.add_parser("publish", help="发布指定日期的草稿并构建站点")
    pub.add_argument("--date")
    pub.add_argument("--yes", action="store_true")
    pub.add_argument("--no-push", action="store_true", help="只构建不上传")
    pub.set_defaults(func=cmd_publish)

    s = sub.add_parser("serve", help="本地预览")
    s.add_argument("--port", type=int, default=8000)
    s.add_argument("--published", action="store_true", help="预览已发布的站点而非草稿")
    s.set_defaults(func=cmd_serve)

    args = p.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())