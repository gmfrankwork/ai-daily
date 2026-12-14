[中文](#中文) | [English](#english)

# 贡献 / Contributing

## 中文

### 环境

需要 Python 3.9 或更高版本，以及 [uv](https://docs.astral.sh/uv/)。

```bash
uv sync
cp .env.example .env
```

密钥只放在 `.env`。`.env` 已被 `.gitignore` 排除，不要提交。`.env.example` 里只有占位符。

不配置 `DEEPSEEK_API_KEY` 也能用样例数据把站点构建出来。策展会降级为按分数取前若干条。

### 用样例数据构建

```bash
uv run python -m pipeline publish --no-push --yes
```

这条命令按配置时区（`Asia/Shanghai`）的今天读取 `data/daily/`，并重建 `site/`，不上传。仓库里附带最近两天的样例。安装、改稿和部署的其余步骤见 [使用手册](docs/使用手册.md)。

### 不要提交

- `.env` 和任何真实密钥
- `site/`（构建产物，可随时重建）
- `data/raw/`、`data/cache/`、`data/logs/`
- `.venv/` 和临时脚本 `tmp_*.py`

### 版权边界

页面和样例数据只保留标题、本站自写的摘要 / 要点，以及原文链接。不要把原文全文放进仓库或页面。

## English

### Setup

Python 3.9 or newer, and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
cp .env.example .env
```

Keep secrets in `.env` only. `.env` is excluded by `.gitignore`. Do not commit it. `.env.example` has placeholders only.

The site can be built from the sample data without `DEEPSEEK_API_KEY`. Curation falls back to the top items by score.

### Build from the sample data

```bash
uv run python -m pipeline publish --no-push --yes
```

This reads `data/daily/` for today in the configured timezone (`Asia/Shanghai`) and rebuilds `site/` without uploading. The repository includes the latest two days as samples. For the rest of setup, editing, and deployment, see the [usage manual](docs/manual.en.md).

### Do not commit

- `.env` or any real secret
- `site/` (build output; it can be rebuilt at any time)
- `data/raw/`, `data/cache/`, `data/logs/`
- `.venv/` and temporary scripts `tmp_*.py`

### Copyright

Pages and the sample data keep only titles, summaries and key points written for this site, and links to the originals. Do not put full article text in the repository or on the pages.
