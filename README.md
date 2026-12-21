# searchart

A news search engine over one week of English news from GDELT, 2026-12-12 to 2026-12-18 UTC.
`GET /search?q=` returns the 5 most relevant articles. The design is in [docs/design](docs/design/README.md).

## Setup

Requires [uv](https://docs.astral.sh/uv/) and Python 3.14.

```sh
make           # lists the commands
make install   # dependencies
make build     # download the week from GDELT (3.3 GB, 4 min), then build silver and gold (2 min)
make test      # tests
```

`make build` runs `searchart fetch` then `searchart process`; each can also run on its own with
`uv run searchart <step>`.

The week is set in `searchart.toml`; change it to rebuild another period.

`make build` skips what is already done, so a second run takes a second. It does not notice a
change to the processing code, nor a period that starts earlier: in both cases, rebuild silver and
gold from bronze (2 min) with `rm -rf data/gold && make build`.

## Explore the data

With the [DuckDB](https://duckdb.org/) CLI (`brew install duckdb`), from the repo root:

```sh
make explore                                  # web interface in the browser
duckdb -init explore.sql data/explore.duckdb  # or a SQL shell
```

Both run `explore.sql` first, so the views are always up to date.

```sql
SHOW TABLES;                      -- gold, silver
DESCRIBE gold;                    -- the schema below
SELECT title, outlet_name, cluster_size FROM gold ORDER BY cluster_size DESC LIMIT 5;
```

| Column | Type | Content |
|---|---|---|
| `url_norm` | text | key: the URL without scheme, `www.` or tracking parameters |
| `url` | text | the URL as published |
| `domain`, `outlet_name` | text | the site and the outlet's name |
| `title`, `description` | text | as published, HTML entities decoded |
| `title_key` | text | the title used to find copies: no outlet suffix, lowercase, no punctuation |
| `published_at` | timestamp | the publication time: the GKG precise time, else the Article List date, else the slot |
| `published_at_source` | text | where `published_at` comes from: `gkg` (precise time in the GKG), `gdelt` (the Article List date) or `seen` (only the time GDELT saw the page, a few hours after publication) |
| `names`, `persons`, `organizations`, `locations` | list of text | from the GKG, empty when the article has no GKG row |
| `first_seen_at` | timestamp | the slot in which GDELT listed the article |
| `cluster_id`, `cluster_size` | text, integer | gold only: the story (its first copy's `url_norm`) and its size so far |

## Data

News metadata from the [GDELT Project](https://www.gdeltproject.org/): the Article List and the
Global Knowledge Graph 2.1.
