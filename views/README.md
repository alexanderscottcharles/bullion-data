# Curated views

Each folder is one view in a client's `<slug>_ai` dataset — the only dataset their
chatbot can read. Each `.sql` file in a folder is one *part*, named after the source key
it needs (e.g. `ads_daily/tiktok_ads.sql`). `setup/build_views.py` UNIONs the parts
whose source the client has and whose raw tables exist, so:

- **New source in an existing category** → add one part file. Every part in a folder
  must return the same columns in the same order.
- **New category** → add a folder.
- **Client lacks a source** → that part is skipped automatically.
- **One source, several parts** → name them `<source>__<anything>.sql`
  (e.g. `meta_organic__facebook.sql`), so a client with only Facebook still gets that part.

Tokens the builder replaces:

| Token | Becomes |
| --- | --- |
| `${source:table}` | `` `project.<dataset for source>.table` `` (e.g. `${shopify:Orders}`) |
| `${source:}` | the dataset itself, for wildcard tables like `${ga4:}events_*` |
| `${tz}` | the client's timezone |
| `{customer_id}`, `{merchant_id}` | that source's ID from the client YAML, digits only |

Parts marked `VERIFY` read connector tables whose column names I couldn't confirm before
the first transfer ran. Run `python setup/show_columns.py <slug>` to print the real columns,
then fix the part.

Keep views small and plain: one row per day or per thing, clear column names. Chatbots
write better SQL against them, and queries stay cheap.
