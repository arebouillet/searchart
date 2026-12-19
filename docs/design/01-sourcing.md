# 01 · Sourcing

Sourcing turns GDELT's public files into clean, deduplicated news documents. It hands them to
Storage as upserts, one 15-minute batch at a time.

## 1. Decisions

| # | Decision | Status |
|---|---|---|
| S1 | One source, **GDELT**, through two of its datasets joined by URL: the **Article List** (title, description) and the **GKG 2.1** (names extracted from the full text) | Decided |
| S2 | English only | Decided |
| S3 | One week of news, taken once. The window (7 full UTC days) is fixed in the config and stated in the README | Decided; dates still to set |
| S4 | The week is ingested as a replay of the source's 15-minute batches, as in production | Decided |
| S5 | Raw files are kept as downloaded, so every later step can be rerun without downloading again | Decided |
| S6 | No crawling of article pages: title, description and names are the indexed text | Proposed (spike: § 2) |
| S7 | Upserts keyed by the normalized URL, and order-independent | Proposed |
| S8 | Dedup runs offline in Sourcing; collapsing duplicates at query time belongs to Ranking | Proposed |
| S9 | Polars for parsing and transforms, Parquet for the staging layer | Proposed |

## 2. Why GDELT

Two candidates were measured on real data from the same day, 2026-12-18 UTC: GDELT and
[Common Crawl CC-NEWS](https://commoncrawl.org/blog/news-dataset-available).

| Criterion | GDELT (Article List + GKG) | CC-NEWS |
|---|---|---|
| English articles per day | 137,460 | 66,145, out of 246,000 HTML pages |
| Download for one week | ≈ 4 GB (Article List ≈ 0.9 GB, GKG ≈ 3 GB) | ≈ 85 GB of WARC files |
| Text per article | title, description (93 %), names from the full text (72 % joined) | full text (median 2,200 characters) |
| Syndicated copies (material for dedup) | 27–30 % of rows share a normalized title with another site | ≈ 2 % |
| Redistribution | free, including commercial use, with citation ([terms](https://www.gdeltproject.org/about.html)) | limited licence; the text stays the publishers' ([terms](https://commoncrawl.org/terms-of-use)) |
| Precision at 5, 30 queries | **74–78 %** with title + description | 68–73 % with full text, 65–69 % with title + description |

**How precision was measured.**
- 30 queries came from news of 2026-12-18 found on the web, and were frozen before any search.
- For each source variant, the top 5 comes from a BM25 search, with identical titles merged.
- Two LLM judges (Claude Haiku and Claude Sonnet) labelled each result blind to source and
  variant. They agree on 95–98 % of the results.
- Each range runs from "every disagreement counts as not relevant" to "every disagreement counts
  as relevant". Per query, GDELT wins 7, CC-NEWS wins 4, and 19 are ties.

**What the measurement does not cover.**
- A single day.
- LLM judges, not yet calibrated against a human sample.
- Judgments made on title and description only.
- Recall is not measured.

The spike code was throwaway and is not in the repo. Its protocol and numbers are recorded here.

**The GKG names.** They make no difference on topic queries (73–78 % with them, 74–78 %
without). On person queries they find 1.6 to 5.2 times more articles. For example, "Jensen Huang"
matches 125 articles on title and description, 656 with the names. In 24 of 26 articles checked,
the name really is on the page. Some articles only mention the person indirectly. One found this
way for "Umar Kremlev": *"European Union Hits Donald Trump Jr.'s Wedding Benefactor With
Sanctions"*.

## 3. Inputs

| | Article List | GKG 2.1 |
|---|---|---|
| URL | `https://data.gdeltproject.org/gdeltv3/gal/YYYYMMDDHHMMSS.gal.json.gz` | `https://data.gdeltproject.org/gdeltv2/YYYYMMDDHHMMSS.gkg.csv.zip` |
| Cadence | one file per minute, clustered in the minutes after each quarter hour; a minute without a file returns 404 | one file every 15 minutes |
| Format | JSON lines, gzip | tab-separated, no quoting, zip |
| Fields used | url, domain, outletName, title, desc, lang, date, author | DocumentIdentifier (url), V2.1AllNames, V1Persons, V1Organizations, V1Locations, V1Themes, V1.5Tone, V2.1Quotations, extras: PAGE_TITLE, PAGE_PRECISEPUBTIMESTAMP |
| Integrity | none published; gzip and JSON validated on read | size and md5 listed in `masterfilelist.txt` |
| Measured on 2026-12-18 | 190 files, 128 MB (all languages) | 96 files, ≈ 430 MB |
| Documentation | [announcement](https://blog.gdeltproject.org/announcing-the-gdelt-article-list-rss-feed/) | [codebook](http://data.gdeltproject.org/documentation/GDELT-Global_Knowledge_Graph_Codebook-V2.1.pdf) |

**Traps measured during the study.**
- **The CDN caches 404s for an hour.** A request made before a file is published caches the 404
  on `data.gdeltproject.org` for everyone, for one hour. Read from
  `storage.googleapis.com/data.gdeltproject.org/...` instead.
- **The manifest runs ahead of the CDN.** The GKG manifest (`lastupdate.txt`) can list files that
  the CDN still answers with 404. Over 13 days, no 15-minute slot was actually missing.
- **The Article List has no manifest.** Its files are found by trying each minute, a 404 meaning
  no file.
- **The `date` field mixes two meanings.** It is the publication time when GDELT found one, else
  the time GDELT first saw the article.
- **Old articles reappear.** For example, an article from 2018 was re-seen on 2026-12-18.
- **Titles carry HTML entities**, and often a « - Site Name » suffix.

## 4. Pipeline

```mermaid
flowchart LR
    G["GDELT<br/>storage.googleapis.com"] -->|"fetch, verify,<br/>fetch ledger"| RAW[("raw/<br/>files as downloaded")]
    RAW -->|"parse, 1 file → 1 file"| STG[("staging/<br/>Parquet")]
    STG --> CL["clean,<br/>normalize"]
    CL --> J["join<br/>Article List ↔ GKG"]
    J --> D["dedup<br/>story clusters"]
    D --> E["enrich<br/>(embeddings, …)"]
    E -->|"document upserts"| ST[("Storage")]
    RUN["run report"] -.- RAW & STG & J & D
```

**A batch is one 15-minute slot** `T`. It holds the GKG file stamped `T` and the Article List files
stamped within `[T, T + 15 min)`. Mapping a minute file to a slot exactly is left to the builder;
the join (§ 4.4) does not depend on it.

### 4.1 Fetch

- **The fetch ledger** holds one row per expected file: dataset, slot, url, expected size and md5
  (GKG), status (`pending`, `ok`, `absent`, `failed`), attempts, bytes, sha256, time.
- **A rerun fetches only what is not `ok`.** A file is written under a temporary name, verified,
  then renamed into `data/raw/<dataset>/<yyyy>/<mm>/<dd>/`.
- **What a 404 means depends on the dataset.**
  - For an Article List minute, it means the file is `absent`, which is normal.
  - For a GKG slot listed in the manifest, the fetch retries with backoff, then marks the file
    `failed` and reports it.
- **Requests are polite.** Concurrency is bounded, and no file is requested before its slot is
  published.

### 4.2 Parse

- Each raw file gives one Parquet file in `data/staging/<dataset>/`, which keeps the lineage.
- Malformed lines are counted and skipped, never fatal.
- Article List rows outside `lang == "en"` are dropped here.
- The staging schema is versioned.

### 4.3 Clean and normalize

| Field | Rule | Status |
|---|---|---|
| `url_norm` (primary key) | Lowercase host, strip `www.`, drop the fragment and tracking parameters (`utm_*`, `fbclid`, `gclid`…), strip the trailing `/` | Proposed |
| `title` | HTML-unescape and trim. The display title stays as published | Proposed |
| `title_key` | Lowercase, strip the « - Site Name » suffix, collapse punctuation. Used by dedup | Proposed |
| `description` | HTML-unescape. Emptied when the same text appears on many URLs of one domain (site boilerplate) | Proposed; threshold to measure |
| `published_at` | The GKG precise publication time, else the Article List `date`. `published_at_source` records which one | Proposed |
| `is_stale` | Published well before the window starts (for example, the 2018 article). Kept, flagged for Ranking | Proposed; threshold Work in progress |
| Noise | Measure first, then a short, justified domain blocklist (betting promotion pages showed up in the spike) | Work in progress |

### 4.4 Join: Article List ↔ GKG

- **Measured coverage.** 72 % of the English Article List articles of 2026-12-18 have a GKG row
  the same day. The rest keep empty names.
- **The two sides arrive in any order.** Sourcing emits two kinds of upserts keyed by `url_norm`:
  - *article fields*, from the Article List;
  - *name fields*, from the GKG.

  Storage merges them whatever the arrival order. A document becomes searchable once its article
  fields exist.
- **URLs seen only in the GKG** have a title but no description. They are ignored for now and
  counted in the run report. Work in progress: whether to index them.

### 4.5 Dedup

Work in progress. This step gets its own design pass, because it is one of the deep parts. The
principles proposed so far:

1. **Exact URL.** `url_norm` is the key, so a URL is stored once.
2. **Syndicated copies.** The same `title_key` within a time window goes to the same story
   cluster. Measured: 27–30 % of rows share a title key with another site, in clusters of up to
   80 copies.
3. **Same story, different headline.** Near-duplicates on title + description, for example with
   MinHash. The GKG names confirm a match: on title-duplicate pairs, persons and organizations
   overlap by Jaccard ≥ 0.5 in 91–93 % of cases, against 0.1 % on random pairs.

The output is `cluster_id`, `cluster_size` and a representative for each cluster. When a new
article joins an existing cluster, Sourcing emits an update of that cluster's size.

### 4.6 Enrich

Work in progress, decided together with Retrieval.
- **Embeddings** are computed at ingestion; the model is not chosen yet.
- **A one-sentence topic per story, written by an LLM**, is optional. It would be computed once per
  cluster representative, behind a cost cap, a content-addressed cache and a dry run.

## 5. Run report

Every run writes `data/reports/<run_id>.json` and prints a summary:
- **files:** expected, `ok`, `absent`, `failed`;
- **rows:** read, kept, and dropped by reason (not English, empty title, malformed, duplicate URL);
- **join and dedup:** join rate, dedup rate, cluster size distribution;
- **dates:** `published_at` coverage by source.

A threshold breach is a warning, for example a join rate under 50 %.

## 6. Make targets (Proposed)

| Target | Does |
|---|---|
| `make fetch` | Download the window into `data/raw/`, using the fetch ledger |
| `make process` | raw → staging → clean, join, dedup, enrich → upserts into Storage |
| `make snapshot` | Package the store, compute checksums |
| `make data` | Download the published snapshot from the GitHub Release (reviewer path) |

## 7. Output contract to Storage

One document per `url_norm`. Status: Proposed, to align with [02-storage.md](02-storage.md).

| Field | Type | From | Notes |
|---|---|---|---|
| `url_norm` | text, key | Article List | |
| `url` | text | Article List | as published, returned by `/search` |
| `domain`, `outlet_name` | text | Article List | `source` in the API |
| `title` | text | Article List | BM25 field |
| `description` | text | Article List | BM25 field, can be empty |
| `names` | list of text | GKG | BM25 field, can arrive late or never |
| `persons`, `organizations`, `locations` | list of text | GKG | for filters or dedup, not indexed by default |
| `themes`, `tone` | list, float | GKG | stored, not used for ranking (too noisy in the study) |
| `published_at`, `published_at_source` | timestamp, text | GKG or Article List | |
| `first_seen_at` | timestamp | file slot | |
| `is_stale` | bool | clean step | |
| `cluster_id`, `cluster_size` | text, int | dedup | `cluster_size` changes as the story grows |
| `embedding` | vector | enrich | Work in progress |
| `source_files` | list of text | fetch | lineage |

## 8. Volumes

| | One day (measured, 2026-12-18) | One week (estimated × 7) |
|---|---|---|
| Article List files | 190, 128 MB | ≈ 1,330, ≈ 0.9 GB |
| GKG files | 96, ≈ 430 MB | 672, ≈ 3 GB |
| English articles, before dedup | 137,460 | ≈ 960,000 |

## 9. Left out, and why

- **Continuous ingestion and scheduling.** The pipeline consumes batches, so it could run every
  15 minutes; it is run once on a fixed week.
- **Crawling article pages.** The spike shows title + description + names match full text for
  precision. It would also mean fetching ≈ 1 M pages, some of them blocked or paywalled. On a
  sample of 40 pages, 75 % could be fetched.
- **Other languages.** GDELT has a translated stream, with titles left in their original language.
- **CC-NEWS.** Measured and set aside: see § 2.
- **GDELT Web NGrams 3.0.** It holds text fragments around every word, but weighs ≈ 50 GB a week.

## 10. Open questions

1. The exact dates of the window.
2. Whether to list the Article List files through the storage bucket instead of trying every
   minute.
3. Whether to index URLs seen only in the GKG.
4. The thresholds for stale articles, boilerplate descriptions and the noise blocklist.
5. The near-duplicate method for dedup level 3, and its time window.
6. Whether to keep the spike's 30 queries and their labels as the seed of the evaluation set.
