[中文](README.md) | [English](README.en.md)

# AI Daily

Daily Chinese and English AI news rankings, plus X highlights: collected automatically, curated by an LLM, and published as a static site on Cloudflare Pages.

Reference site: https://frankaidaily.pages.dev

<img src="docs/images/home.png" alt="Home" width="100%">
<p align="center">Home</p>

<table>
<tr>
<td width="50%" align="center" valign="top">
<img src="docs/images/xhot.png" alt="X Hot Topics" width="100%">
<br>
X Hot Topics
</td>
<td width="50%" align="center" valign="top">
<img src="docs/images/home-mobile.png" alt="Mobile" width="100%">
<br>
Mobile
</td>
</tr>
</table>

For installation, daily publishing, edits, and deployment, see the [usage manual](docs/manual.en.md). To contribute, see [CONTRIBUTING.md](CONTRIBUTING.md).

Each issue includes:

| Section | Count | Data | Pages |
|---|---|---|---|
| Chinese picks | About 10 | `data/daily/YYYY-MM-DD.json` → `zh` | `/zh`, `/d/<date>-zh` |
| English picks | About 10 | Same file → `en` | `/en`, `/d/<date>-en` |
| Paper picks | About 5 | Same file → `papers` | `/d/<date>-papers` |
| X highlights | Several groups, split into 4 columns such as products, infrastructure, and the Chinese ecosystem | `data/xhot/YYYY-MM-DD.json` | `/x`, `/x/<date>` |

> **About X highlights:** The daily routine writes X highlights to `data/xhot/YYYY-MM-DD.json`. During `publish` / `build`, `pipeline/render.py` renders them into the `/x` pages.
> **The pipeline does not yet have a command that fetches X automatically.** Prepare the X highlights separately and put them in `data/xhot/`. See `data/notes/xhot-editorial.md` for the editorial standard.

---

## Layout

```
config/
  settings.yaml        Site / fetch / scoring / LLM / publish / analytics / X highlights
  sources.yaml         News sources (tier / type / filters)
pipeline/
  collect.py           Fetch, normalize, and filter by recency, keywords, and media allow/deny lists
  rank.py              Cluster similar titles, deduplicate, and score
  curate.py            DeepSeek picks items and writes summaries (falls back to top N by score on failure)
  body.py              Fetch article bodies to improve summaries (disk cache)
  papers.py            Paper section (HF Daily Papers + arXiv)
  contrast.py          Differences between Chinese and English coverage
  editorial.py         Editorial intro
  render.py            Jinja2 → static site (including X highlight pages)
  cli.py               Commands: fetch / build / publish / serve
templates/             Page templates and styles
data/
  daily/               Daily Chinese and English issues (this repo includes the latest two days as samples)
  xhot/                Daily X highlights (this repo includes the latest two days as samples)
  notes/               Hand-written intros + X highlight editorial standard
  raw/                 Fetch snapshots (generated at runtime, not committed)
  cache/               Article-body cache (generated at runtime, not committed)
site/                  Build output (generated at runtime, not committed), used as the Cloudflare Pages output directory
scripts/               Helper scripts (historical backfill, macOS scheduled jobs)
```

Data and rendering are separate: `data/daily/*.json` and `data/xhot/*.json` are the source of truth, and `site/` can be deleted and rebuilt at any time.

---

## Quick start

Requires Python ≥ 3.9 and [uv](https://docs.astral.sh/uv/).

```bash
uv sync
cp .env.example .env     # Fill in DEEPSEEK_API_KEY; .env is excluded by .gitignore

uv run python -m pipeline fetch                  # Fetch only, to check source health
uv run python -m pipeline build                  # Fetch → score → curate; with enough items, mark the day published and build site/
uv run python -m pipeline serve --published      # Preview the built site locally
uv run python -m pipeline publish --no-push      # Build site/ from existing data, without uploading
```

`config/settings.yaml` sets `publish.auto: true`. A plain `build` therefore marks the day published and rebuilds `site/` when there are enough items (at least 5 Chinese and 5 English). It does not upload unless `publish.wrangler.enabled` is `true` (the default is `false`). `build --publish` does the same: it builds the site after generating the issue. Upload still happens only when wrangler is enabled, and `build` does not handle `publish.git_push`.

To review a draft before publishing, set `publish.auto` to `false`. `build` then writes only a draft and the preview `site/_draft/preview.html`, which `serve` shows:

```bash
uv run python -m pipeline serve                  # Preview site/_draft/preview.html locally
```

- `build --date YYYY-MM-DD` sets the date; `build --force` overwrites data for a date that is already published.
- `publish` asks for confirmation by default; `--yes` skips it. `--no-push` builds only and does not deploy. `publish` uploads when `publish.wrangler.enabled` is `true`; otherwise, if `publish.git_push` is `true` and `--no-push` is not set, it pushes git. `build` does not push.
- Without `DEEPSEEK_API_KEY`, curation falls back to the top 10 by score, and the pipeline still runs.

---

## LLM: DeepSeek

`config/settings.yaml → llm` uses DeepSeek by default (`https://api.deepseek.com/v1`, `deepseek-chat`).
The key is read from the `DEEPSEEK_API_KEY` environment variable (`llm.api_key_env` can rename it). You can switch to another OpenAI-compatible endpoint.

---

## Deploy to Cloudflare Pages

### A. Direct upload with wrangler (recommended)

```bash
npx wrangler login                      # Authorize in the browser once
npx wrangler pages project create <your-project> --production-branch main   # Once only
# Edit config/settings.yaml: set publish.wrangler.project to your project name, and publish.wrangler.enabled: true
uv run python -m pipeline publish --yes  # Build + upload
```

In CI or other non-interactive environments, use the `CLOUDFLARE_API_TOKEN` and `CLOUDFLARE_ACCOUNT_ID` environment variables instead of `wrangler login`.
The wrangler version is pinned in `publish.wrangler.version`, so an upstream change from `@latest` does not break deploys.

### B. GitHub + Pages automatic builds

1. Push the repository. In Pages → Connect to Git, leave the build command empty and set the output directory to `site`.
2. Set `publish.git_push: true`. After that, `publish` (without `--no-push`, and while `publish.wrangler.enabled` is still `false`) commits and pushes, and Pages builds from that push. `build` does not handle `git_push`.

Note: `site/` is not committed by default. If you use the GitHub build, the repository has to contain the build output, or Pages has nothing to publish. Direct upload with wrangler (above) is simpler.

Do not connect this repository to a Pages project that is already serving a live site. An older build can overwrite what is online.

Before deploying, change `site.title`, `site.author`, and `site.base_url` in `config/settings.yaml` to your own site name and domain.


---

## Analytics: Cloudflare Web Analytics

`config/settings.yaml → analytics.cloudflare_token` is empty by default, so no analytics script is injected.
To enable analytics, get a token from Cloudflare Dashboard → Web Analytics → Add a site and fill it in. The template injects the beacon automatically.
If Web Analytics is already enabled on the Pages project, leave this empty to avoid double counting.

---

## Scheduled runs (optional, macOS)

`scripts/daily.sh` runs `uv run python -m pipeline build --publish`, writes logs to `data/logs/`, and reports the result with a macOS notification, Bark, or Telegram.
`scripts/catchup.sh` runs once more if that day's draft is missing. `scripts/enable-daily.sh` / `scripts/disable-daily.sh` turn an installed launchd job on or off.
This repository **does not include** the launchd `.plist` files or an installer. Write them for your own paths if you need them. On Linux, cron can call `scripts/daily.sh`.

`backfill_*.py`, `reprocess.py`, `refill.py`, `fix_thin.py`, and `fill_points.py` under `scripts/` are helpers for backfilling or rewriting historical data. Daily runs do not need them.

---

## Contributing

Setup, the sample build, secrets, and the copyright boundary are in [CONTRIBUTING.md](CONTRIBUTING.md).

---

## Copyright

Pages keep only the title, summaries and key points written for this site, and a link to the original. They do not republish full articles. The sample data contains only these fields as well.

---

## License

[MIT](LICENSE)
