[中文](README.md) | [English](README.en.md)

# AI 日报

每日中英文 AI 热点榜单 + X 热点：机器采集、LLM 策展、静态发布到 Cloudflare Pages。

参考站点：https://frankaidaily.pages.dev

<img src="docs/images/home.png" alt="首页" width="100%">
<p align="center">首页</p>

<table>
<tr>
<td width="50%" align="center" valign="top">
<img src="docs/images/xhot.png" alt="X热点" width="100%">
<br>
X热点
</td>
<td width="50%" align="center" valign="top">
<img src="docs/images/home-mobile.png" alt="手机版" width="100%">
<br>
手机版
</td>
</tr>
</table>

从安装到每天出刊、改稿和部署，见 [使用手册](docs/使用手册.md)。参与贡献见 [CONTRIBUTING.md](CONTRIBUTING.md)。

每天一期，包含：

| 板块 | 数量 | 数据 | 页面 |
|---|---|---|---|
| 中文选题 | 约 10 条 | `data/daily/YYYY-MM-DD.json` → `zh` | `/zh`、`/d/<日期>-zh` |
| 英文选题 | 约 10 条 | 同上 → `en` | `/en`、`/d/<日期>-en` |
| 论文精选 | 约 5 篇 | 同上 → `papers` | `/d/<日期>-papers` |
| X热点 | 若干组，按产品／基建／中文生态等分 4 栏 | `data/xhot/YYYY-MM-DD.json` | `/x`、`/x/<日期>` |

> **关于 X热点**：X热点由每天的例行任务整理后写入 `data/xhot/YYYY-MM-DD.json`，`publish` / `build` 时由 `pipeline/render.py` 渲染成 `/x` 页面。
> **管线目前还没有自动抓取 X 的命令**，X热点需要另行准备好再放进 `data/xhot/`。编辑标准见 `data/notes/xhot-editorial.md`。

---

## 目录

```
config/
  settings.yaml        站点 / 抓取 / 打分 / LLM / 发布 / 统计 / X热点 参数
  sources.yaml         新闻源清单（tier / 类型 / 过滤规则）
pipeline/
  collect.py           抓取 + 归一化 + 时效 / 关键词 / 媒体黑白名单过滤
  rank.py              标题聚类去重 + 打分
  curate.py            DeepSeek 挑选条目并写摘要（失败自动降级为按分数取前 N）
  body.py              抓原文正文，提高摘要质量（带磁盘缓存）
  papers.py            论文板块（HF Daily Papers + arXiv）
  contrast.py          中英视角差异
  editorial.py         编辑导语
  render.py            Jinja2 → 静态站（含 X热点页面）
  cli.py               命令入口：fetch / build / publish / serve
templates/             页面模板 + 样式
data/
  daily/               每日中英文成品（本仓库只附最近两天样例）
  xhot/                每日 X热点（本仓库只附最近两天样例）
  notes/               人写导语 + X热点编辑标准
  raw/                 抓取快照（运行时生成，不入库）
  cache/               正文缓存（运行时生成，不入库）
site/                  构建产物（运行时生成，不入库），作为 Cloudflare Pages 的输出目录
scripts/               辅助脚本（历史数据回填、macOS 定时任务）
```

数据与渲染解耦：`data/daily/*.json` 与 `data/xhot/*.json` 是事实来源，`site/` 随时可以删掉重建。

---

## 快速开始

需要 Python ≥ 3.9 和 [uv](https://docs.astral.sh/uv/)。

```bash
uv sync
cp .env.example .env     # 填入 DEEPSEEK_API_KEY；.env 已被 .gitignore 排除

uv run python -m pipeline fetch                  # 只抓取，检查各新闻源健康度
uv run python -m pipeline build                  # 抓取 → 打分 → 策展；条数足够时标为已发布并构建 site/
uv run python -m pipeline serve --published      # 本地预览已构建的站点
uv run python -m pipeline publish --no-push      # 用已有数据构建 site/，不上传
```

当前 `config/settings.yaml` 里 `publish.auto: true`。因此普通的 `build` 在条数足够时（中文、英文都不少于 5 条），会直接把这一天标成已发布，并重建 `site/`。它不会上传，除非 `publish.wrangler.enabled` 为 `true`（默认 `false`）。`build --publish` 的效果相同：生成后直接构建站点；上传同样只在 wrangler 开启时发生，并且 `build` 不会处理 `publish.git_push`。

如果想先审稿再发布，把 `publish.auto` 改成 `false`。这时 `build` 只写出草稿，并生成预览 `site/_draft/preview.html`，`serve` 预览的就是这份草稿：

```bash
uv run python -m pipeline serve                  # 本地预览 site/_draft/preview.html
```

- `build --date YYYY-MM-DD` 指定日期；`build --force` 覆盖已发布的同日期数据。
- `publish` 默认会要求确认，`--yes` 跳过确认；`--no-push` 只构建不部署。`publish` 在 `publish.wrangler.enabled` 为 `true` 时上传；否则若 `publish.git_push` 为 `true` 且未加 `--no-push`，则推送 git。`build` 不会推送。
- 没有配置 `DEEPSEEK_API_KEY` 时自动降级为「按分数取前 10」，管线仍能跑通。

---

## LLM：DeepSeek

`config/settings.yaml → llm` 默认使用 DeepSeek（`https://api.deepseek.com/v1`，`deepseek-chat`），
密钥从环境变量 `DEEPSEEK_API_KEY` 读取（`llm.api_key_env` 可改名）。也可以换成其他 OpenAI 兼容端点。

---

## 部署到 Cloudflare Pages

### A. wrangler 直传（推荐）

```bash
npx wrangler login                      # 浏览器授权一次
npx wrangler pages project create <你的项目名> --production-branch main   # 只需一次
# 修改 config/settings.yaml：publish.wrangler.project 改成你的项目名，publish.wrangler.enabled: true
uv run python -m pipeline publish --yes  # 构建 + 上传
```

CI 或无交互环境用 `CLOUDFLARE_API_TOKEN` + `CLOUDFLARE_ACCOUNT_ID` 环境变量替代 `wrangler login`。
wrangler 版本锁定在 `publish.wrangler.version`，避免 `@latest` 上游依赖变动导致部署失败。

### B. GitHub + Pages 自动构建

1. 推送仓库，Pages → Connect to Git，构建命令留空，输出目录 `site`。
2. `publish.git_push: true`，之后 `publish`（未加 `--no-push`，且 `publish.wrangler.enabled` 仍为 `false`）会提交并推送，由 Pages 构建。`build` 不会处理 `git_push`。

注意：`site/` 默认不入库。如果走 GitHub 自动构建，需要让仓库里有构建产物，否则 Pages 没有可发布的文件。更省事的是用上面的 wrangler 直传。

不要把这个仓库接到正在对外提供内容的 Pages 项目上，避免旧构建覆盖线上内容。

部署前把 `config/settings.yaml` 里的 `site.title`、`site.author`、`site.base_url` 改成你自己的站名和域名。

---

## 统计：Cloudflare Web Analytics

`config/settings.yaml → analytics.cloudflare_token` 默认为空（不注入统计脚本）。
需要统计时，在 Cloudflare Dashboard → Web Analytics → Add a site 拿到 token 填进去，模板会自动注入 beacon。
如果在 Pages 项目内开启了 Web Analytics，这里保持留空，避免重复计数。

---

## 定时运行（可选，macOS）

`scripts/daily.sh` 会执行 `uv run python -m pipeline build --publish`，日志写到 `data/logs/`，并用 macOS 通知、Bark 或 Telegram 提醒结果。
`scripts/catchup.sh` 在当天草稿缺失时补跑一次。`scripts/enable-daily.sh` / `scripts/disable-daily.sh` 用于开关已安装的 launchd 任务。
本仓库**没有附带** launchd 的 `.plist` 文件和安装脚本，需要的话请按自己的路径自行编写；Linux 可以用 cron 调用 `scripts/daily.sh`。

`scripts/` 下的 `backfill_*.py`、`reprocess.py`、`refill.py`、`fix_thin.py`、`fill_points.py` 是历史数据回填 / 重写用的辅助脚本，日常运行不需要。

---

## 参与贡献

环境、样例构建、密钥和版权边界见 [CONTRIBUTING.md](CONTRIBUTING.md)。

---

## 版权边界

页面只保留标题、本站自写的摘要 / 要点和原文链接，不转载原文全文。样例数据同样只包含这些字段。

---

## 许可证

[MIT](LICENSE)
