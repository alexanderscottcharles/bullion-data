# bullion-data

Each client's marketing data lands in its own BigQuery datasets in one Google Cloud
project. Each client's team asks questions in their own chatbot (Claude, or ChatGPT in
Slack) through Google's BigQuery MCP endpoint, and can only read their own curated views.

```
sources ──▶ <slug>_<source> raw datasets ──▶ <slug>_ai curated views ──▶ BigQuery MCP ──▶ client's chatbot
```

Plan and source list: https://claude.ai/artifact/RUgUpwHP8Q3q8vkxmxpn4W

## How data gets in

| Path | Sources | Where it's set up |
| --- | --- | --- |
| Native export | GA4, Search Console | In GA4 and Search Console settings (`setup/status.py` prints the steps) |
| Managed transfer | Shopify, Klaviyo, Google Ads, Merchant Center, Meta ads | `setup/create_transfers.py`; Meta ads in the console (OAuth) |
| Nightly job | Clarity, Bing, TikTok ads, TikTok organic, TikTok Shop affiliates, Facebook + Instagram organic, vendor exports (subscriptions, reviews, Salience) | `bullion/sources/`, run by the `bullion-sources` Cloud Run job |

## Layout

```
project.yaml            project ID, location, defaults
clients/<slug>.yaml     one file per client: IDs, secret names, who can query
bullion/                the nightly job: config, BigQuery loader, runner
bullion/sources/        one file per custom source (+ _template.py)
bullion/catalog.py      every known source, its category and path
views/<view>/<src>.sql  curated views, one part per source
setup/                  setup, transfers, views, access, deploy
tests/                  mocked-API tests for every source and the view builder
```

## First-time setup

```bash
pip install -r requirements.txt
gcloud auth login && gcloud auth application-default login
./setup/setup_project.sh          # APIs, service account, GSC grant, drop bucket
```

## Adding a client

1. `cp clients/_template.yaml clients/<slug>.yaml`, delete sources they don't use, fill in IDs.
2. Store each secret the file names:
   `printf %s 'VALUE' | gcloud secrets create <secret-name> --data-file=-`
3. `python setup/status.py <slug>`: does the GA4 and Search Console steps it lists, plus
   the Meta ads transfer in the console.
4. `python setup/create_transfers.py <slug>`
5. `./setup/deploy_job.sh` (bakes the new client into the nightly job), then
   `gcloud run jobs execute bullion-sources --region us-central1 --wait`
6. Next day: `python setup/build_views.py <slug>` then `python setup/grant_access.py <slug>`
7. In the client's chatbot, add the connector `https://bigquery.googleapis.com/mcp`
   with your Google OAuth client ID and secret (Google Cloud > Google Auth Platform >
   Clients). Their users sign in with the Google accounts listed in their YAML.

## Adding or swapping a source

- **New vendor in a category** (e.g. picking a reviews tool): write
  `bullion/sources/<vendor>.py` from `_template.py`, register it, point the client's YAML
  block at it (`reviews: {source: <vendor>, ...}`), and update `views/reviews/reviews.sql`.
- **New category**: add it to `bullion/catalog.py`, a source file, and a `views/` folder.
- **No API yet**: use `source: vendor_export` and drop CSV/JSON exports in the client's
  folder in the drop bucket. Every column lands as text.

## Running locally

```bash
python -m bullion.run --client sleepeq --source clarity --dry-run   # fetch, count rows, load nothing
python -m pytest -q                                                 # tests, no network
python setup/build_views.py --dry-run                               # print every view's SQL
```

Locally, any secret can come from an environment variable named after it in
UPPER_SNAKE_CASE (`CLARITY_TOKEN_SLEEPEQ=...`).

## Things to check after the first real run

- `VERIFY` comments mark connector columns I couldn't confirm in advance: Shopify
  Orders, Klaviyo, Google Ads, Merchant Center and Meta ads tables. Run
  `python setup/show_columns.py <slug> <source>` and fix the part in `views/`.
- Meta and TikTok rename metrics often. The organic Meta job logs any metric Meta
  rejects and keeps going: check the job's logs after each Graph API release.
- Bing retired its SOAP and POX APIs on Aug 31, 2026. If the JSON calls stop
  answering, set `BING_API_BASE` (see `bullion/sources/bing.py`).
- TikTok Shop affiliate endpoints are versioned by date: confirm `orders_path` in
  Partner Center before relying on it.
- Clarity only keeps the last 1-3 days, so its history starts when the job first runs.

## Costs

Roughly $0-25/month on the Google side for 3-5 small brands (estimate). Set a
per-user daily query cap (IAM & Admin > Quotas > "Query usage per day per user") so a
runaway chatbot query can't run up the bill.
