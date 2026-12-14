[中文](使用手册.md) | [English](manual.en.md)

# Usage manual

This manual explains how to run AI Daily, publish an issue each day, edit the content, and deploy. For what the project does and how the tree is laid out, see the [README](../README.en.md) at the repository root.

## 1. Setup

You need:

- Python 3.9 or newer
- [uv](https://docs.astral.sh/uv/)
- Optional: a DeepSeek API key. The pipeline still runs without one. Curation falls back to "the top 10 by score"
- Optional: Node.js (to run `npx wrangler`) and a Cloudflare account, if you want to upload to Cloudflare Pages

From the repository root:

```bash
uv sync
cp .env.example .env
```

Open `.env` and replace `DEEPSEEK_API_KEY` with your own key. `.env` is excluded by `.gitignore`. Do not commit it.

`CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` can stay empty for now. Fill them in only when uploading with wrangler and you have not already run `npx wrangler login`.

## 2. Check that the news sources are healthy

```bash
uv run python -m pipeline fetch
```

This only fetches. It does not generate an issue. When it finishes, it prints each source's status: how many items were fetched, how many were kept after filtering, and whether the source failed. Raw results are written to `data/raw/`. That directory is not committed.

If many sources are `FAIL`, check the network first. If too few sources succeed, a later issue is refused because there are not enough items.

## 3. Generate an issue

```bash
uv run python -m pipeline build
```

The flow is: fetch → cluster, deduplicate, and score → DeepSeek picks items and writes summaries → paper picks → editorial intro → write that day's data.

The result is written to `data/daily/YYYY-MM-DD.json`. The date defaults to today in the configured timezone, which is `Asia/Shanghai`.

Common flags:

```bash
uv run python -m pipeline build --date 2026-12-14
uv run python -m pipeline build --force
uv run python -m pipeline build --publish
```

- `--date` sets the date.
- If that day is already `published`, `build` refuses to overwrite it by default, so a date that is already online does not disappear from the archive. Add `--force` when you really want to redo it.
- If Chinese or English has fewer than 5 items, the command exits with code 2 and says publishing was refused. The draft file is kept.

`config/settings.yaml` currently has `publish.auto: true`. A plain `build` therefore marks the day published and rebuilds `site/` when there are enough items. It does not upload unless `publish.wrangler.enabled` is `true`. `--publish` does the same thing: it builds the site right after generating the issue.

To review a draft before publishing, set `publish.auto` to `false`. `build` then writes only a `draft` and the preview `site/_draft/preview.html`.

## 4. Preview locally

When `publish.auto` is `false`, preview the draft:

```bash
uv run python -m pipeline serve
```

Open `http://localhost:8000/` in a browser. You can also open `site/_draft/preview.html` directly.

To view the site that has already been built:

```bash
uv run python -m pipeline serve --published
```

Change the port with `--port`, for example `--port 8080`.

## 5. Edit today's picks

Open `data/daily/YYYY-MM-DD.json`.

- `zh` is the Chinese picks, `en` is the English picks, and `papers` is the paper picks.
- To remove an item, delete that object from the matching array. To reorder, change the array order and check `rank`.
- Each item should mainly keep `title`, `url`, `source`, `summary`, `why`, and `points`. The page shows the title, this site's summary, and a link to the original. Do not paste the full article text.
- `editor_note` is the intro at the top of the page.

After editing, rebuild without uploading:

```bash
uv run python -m pipeline publish --date 2026-12-14 --yes --no-push
```

`publish` marks an unpublished draft as `published`, then rebuilds `site/` from everything in `data/daily/` and `data/xhot/`. `--yes` skips the confirmation. In a non-interactive environment, the command stops and asks for confirmation unless you pass `--yes`.

## 6. Write the intro yourself

To write the one-line intro at the top of that day's page yourself, create `data/notes/YYYY-MM-DD.md`, for example `data/notes/2026-12-14.md`. Only the first 300 characters are used.

During `build`, this file is used when it exists. Otherwise the intro is generated. For a day that already exists, you can also edit `editor_note` in the JSON and run `publish --no-push` again.

See `data/notes/README.md` for how to write it.

## 7. Add X highlights

The pipeline has no command that fetches X automatically. Prepare the X highlights ahead of time and save them as:

```text
data/xhot/YYYY-MM-DD.json
```

Then run `publish`, or `build` with automatic publishing on. The pages show up at `/x` and `/x/YYYY-MM-DD`.

The file is one object. The main fields are:

| Field | Meaning |
|---|---|
| `title` | Section title, for example "X AI 日报" |
| `date` | Date, `YYYY-MM-DD` |
| `weekdayHint` | Weekday, for example "周一" |
| `window` | Time range covered |
| `coverage` | Coverage, for example "完整" |
| `summary` | Summary of this issue |
| `storyCount` | Number of story groups |
| `editor_note_list` | Intro for the list page |
| `sections` | Columns. Each column has `id`, `title`, and `stories` |

Each item in `stories` has `id`, `title`, `what` (what happened), `why` (why it is worth attention), `posts` (original posts), `verify` (verification), and `judgment` (the limit of the judgment).

Each item in `posts` has `label`, `handle`, `time`, `views`, `likes`, `replies`, and `url`.

See `data/xhot/2026-12-14.json` for a sample. The selection standard is in `data/notes/xhot-editorial.md`: prefer first-hand material from official accounts or evaluation organizations, and numbers that can be checked. Public intros should use the wording "本站编辑标准".

If there is no X highlights file for that date, the Chinese and English pages can still be generated. That day simply has no X highlights page.

## 8. Make it your own site

Before publishing, edit `config/settings.yaml`:

- `site.title`: site name
- `site.author`: author
- `site.base_url`: your site URL. This affects absolute links such as RSS
- `publish.wrangler.project`: your Cloudflare Pages project name

News sources are in `config/sources.yaml`. Each source has `name`, `lang`, `tier`, `type`, and `url`. `tier` 1 is a first-hand source, 2 is a high-quality secondary source, and 3 is general news that needs keyword filtering.

The repository defaults for `site.title`, `site.author`, `site.base_url`, and `publish.wrangler.project` are placeholders. Change them before deploying your own site. The reference site is linked from the README: https://ai-daily-2va.pages.dev.

## 9. Publish to Cloudflare Pages

### Direct upload with wrangler

```bash
npx wrangler login
npx wrangler pages project create <your-project> --production-branch main
```

Then set `publish.wrangler.project` in `config/settings.yaml` to that project name, and set `publish.wrangler.enabled` to `true`.

```bash
uv run python -m pipeline publish --yes
```

To generate `site/` locally and not upload, add `--no-push`.

In CI, or anywhere a browser cannot be opened, use the `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` environment variables instead of `wrangler login`. The wrangler version is pinned by `publish.wrangler.version`. Do not change it to `@latest`.

### Let GitHub trigger a Pages build

1. Push the repository to GitHub.
2. Connect the repository in Cloudflare Pages. Leave the build command empty and set the output directory to `site`.
3. Set `publish.git_push` to `true`. After that, `publish` commits and pushes, and Pages builds.

Note: `site/` is not committed by default. If you use the GitHub build, the repository has to contain the build output, or Pages has nothing to publish. Direct upload with wrangler (above) is simpler.

Do not connect this repository to a Pages project that is already serving a live site. An older build can overwrite what is online.

## 10. Analytics

`analytics.cloudflare_token` in `config/settings.yaml` is empty by default, so no analytics script is injected.

To enable analytics, add the site in Cloudflare Web Analytics and fill in the token. If Web Analytics is already enabled on the Pages project, leave this empty to avoid double counting.

## 11. Scheduled runs

`scripts/daily.sh` runs:

```bash
uv run python -m pipeline build --publish
```

Logs are written to `data/logs/`. On success or failure it tries to send a macOS notification. If `.env` has `BARK_URL`, or both `TG_TOKEN` and `TG_CHAT`, it also sends Bark or Telegram.

After 06:30 Shanghai time, `scripts/catchup.sh` runs `daily.sh` once more if that day's `data/daily/YYYY-MM-DD.json` does not exist yet.

`scripts/enable-daily.sh` and `scripts/disable-daily.sh` only turn an already installed macOS launchd job on or off. This repository does not include the launchd config files or an installer. On Linux, cron can call `scripts/daily.sh`.

`daily.sh` does not generate X highlights. For that day's `/x` to have content, put `data/xhot/YYYY-MM-DD.json` in place before the build.

`backfill_*.py`, `reprocess.py`, `refill.py`, `fix_thin.py`, and `fill_points.py` under `scripts/` fill in fields or rewrite summaries for historical data. Daily publishing does not need them.

## 12. Common questions

**No API key is configured.** The pipeline still runs, but it does not use a model to pick items or write summaries. It takes the top items by score.

**It says a day is already published and refuses to overwrite it.** This protects dates that are already online. When you really want to redo one, use `build --date YYYY-MM-DD --force`.

**It says there is not enough content and refuses to publish.** Chinese or English has fewer than 5 items. Run `fetch` first and see whether many sources failed.

**`publish` says there is no draft.** Run `build` for the same day first.

**`site/` exists locally, but the live site did not update.** `--no-push` only builds. Uploading requires `publish.wrangler.enabled`, or `publish.git_push`, and you must not pass `--no-push`.

**The X highlights page is empty.** Check that `data/xhot/` has the JSON for that date, then rebuild.

## 13. What not to put in the repository

- `.env` and any real secret
- `.venv/`
- `data/raw/`, `data/cache/`, `data/logs/`
- Temporary scripts `tmp_*.py`

Pages keep only the title, summaries and key points written for this site, and a link to the original.
