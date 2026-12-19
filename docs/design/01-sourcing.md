# 01 · Sourcing

Sourcing turns GDELT's public files into clean, deduplicated news documents. It hands them to
Storage as upserts, one 15-minute batch at a time.

## 1. Decisions

| # | Decision | Status |
|---|---|---|
| S1 | One source, **GDELT**, through two of its datasets joined by URL: the **Article List** (title, description) and the **GKG 2.1** (names extracted from the full text) | Decided |
| S2 | English only | Decided |
| S3 | One week of news, taken once. The window (7 full UTC days) applies to the **collection slot**, that is when GDELT saw the article. It is fixed in the config and stated in the README | Decided; dates still to set |
| S4 | The week is ingested as a replay of the source's 15-minute batches, as in production | Decided |
| S5 | Raw files are always kept as downloaded, grouped by batch, so every later step can be rerun without downloading again | Decided |
| S6 | No crawling of article pages: title, description and names are the indexed text | Proposed (spike: § 2) |
| S7 | Sourcing hands Storage **one Parquet file of upserts per batch**, keyed by the normalized URL | Decided |
| S8 | Upserts are partial and order-independent (merge rules in § 4.4) | Proposed |
| S9 | Dedup runs offline in Sourcing; collapsing duplicates at query time belongs to Ranking | Proposed |
| S10 | Three layers: **bronze** = the raw files as downloaded (always kept), then **silver** (stateless) and **gold** (stateful) (§ 4.0) | Decided |
| S11 | Polars for parsing and transforms, Parquet for silver and gold | Proposed |
| S12 | Dedup is **incremental**: batches are processed in slot order, against a state persisted between batches, with a **72 h window on the observation time** (§ 4.5) | Decided |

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
    G["GDELT<br/>storage.googleapis.com"] -->|"fetch, verify<br/>(fetch ledger)"| BR[("<b>bronze</b><br/>raw files as downloaded,<br/>by batch")]
    BR -->|"parse, clean, English,<br/>join (stateless)"| SI[("<b>silver</b><br/>partial records<br/>by url_norm")]
    SI -->|"dedup, enrich<br/>(stateful)"| GO[("<b>gold</b><br/>document upserts,<br/>1 file per batch")]
    GO -->|"load"| ST[("Storage")]
    RUN["run report"] -.- BR & SI & GO
```

**A batch is one 15-minute slot** `T`. It holds the GKG file stamped `T` and the Article List files
stamped within `[T, T + 15 min)`. The slot is assigned when a file lands in bronze, so a bronze
batch is self-contained and can be replayed on its own. The join (§ 4.4) does not depend on this
mapping.

### 4.0 Layers (Decided)

| Layer | Content | Granularity | Rule |
|---|---|---|---|
| **bronze** | The raw files exactly as downloaded (`.gz`, `.zip`), all languages | `data/bronze/slot=<T>/{gal,gkg}/` | Never modified; checksum in the fetch ledger |
| **silver** | Parsed, cleaned and normalized (§ 4.3), English only, Article List and GKG turned into partial records keyed by `url_norm` (§ 4.4). Lineage columns: source file, slot, line number | One Parquet per batch | **Stateless**: a batch's silver depends only on that batch |
| **gold** | Document upserts with story clusters (§ 4.5) and enrichments (§ 4.6): the contract with Storage | One Parquet per batch | **Stateful**: dedup reads the clusters built by earlier batches |

**Why the boundary between silver and gold.** Cleaning is deterministic and local to a batch.
Dedup depends on history, and enrichment depends on a model and costs money. Keeping them in
separate layers lets dedup be rerun with other parameters, or the embedding model be changed,
without redoing the cleaning.

### 4.1 Fetch

- **The fetch ledger** holds one row per expected file: dataset, slot, url, expected size and md5
  (GKG), status (`pending`, `ok`, `absent`, `failed`), attempts, bytes, sha256, time.
- **A rerun fetches only what is not `ok`.** A file is written under a temporary name, verified,
  then renamed into `data/bronze/slot=<T>/<dataset>/`.
- **What a 404 means depends on the dataset.**
  - For an Article List minute, it means the file is `absent`, which is normal.
  - For a GKG slot listed in the manifest, the fetch retries with backoff, then marks the file
    `failed` and reports it.
- **A `failed` GKG file never blocks a batch.** The batch goes on, and its articles have no names
  yet. When a later rerun fetches the file, its name upserts follow, which the order-independent
  merge allows (§ 4.4). The run report flags it as a warning. Status: Proposed.
- **Requests are polite.** Concurrency is bounded, and no file is requested before its slot is
  published.

### 4.2 Parse: bronze → silver

- Silver reads the raw files of a batch directly. Parsing them is cheap: in the study, parsing a
  whole day of both datasets and building four search indexes took 22 s in total.
- Malformed lines are counted and skipped, never fatal.
- Article List rows outside `lang == "en"` are dropped.
- The silver schema is versioned.

### 4.3 Clean and normalize (silver)

| Field | Rule | Status |
|---|---|---|
| `url_norm` (primary key) | Lowercase host, strip `www.`, drop the fragment and tracking parameters (`utm_*`, `fbclid`, `gclid`…), strip the trailing `/` | Proposed |
| `title` | HTML-unescape and trim. The display title stays as published | Proposed |
| `title_key` | Lowercase, strip the « - Site Name » suffix, collapse punctuation. Used by dedup | Proposed |
| `description` | HTML-unescape. Emptied when the same text appears on many URLs of one domain (site boilerplate) | Proposed; threshold to measure |
| `published_at` | The GKG precise publication time, else the Article List `date`. `published_at_source` records which one | Proposed |
| `is_stale` | `first_seen_at − published_at > 72 h`: an old article that resurfaced, like the 2018 one. Kept, and flagged for Ranking. Measured: GDELT sees an article a median 2.0–2.4 h after publication, 87–91 % within 6 h, and 1.1 % more than 7 days later | Proposed |
| Noise | Measure first, then a short, justified domain blocklist (betting promotion pages showed up in the spike) | Work in progress |

### 4.4 Join: Article List ↔ GKG (silver)

- **Measured coverage.** 72 % of the English Article List articles of 2026-12-18 have a GKG row
  the same day. The rest keep empty names.
- **The two sides arrive in any order.** Sourcing emits two kinds of upserts keyed by `url_norm`:
  - *article fields*, from the Article List;
  - *name fields*, from the GKG.

  Storage merges them whatever the arrival order. A document becomes searchable once its article
  fields exist.
- **URLs seen only in the GKG** have a title but no description. They are ignored for now and
  counted in the run report. Work in progress: whether to index them.

**Merge rules.** Status: Proposed. These rules make the result independent of arrival order and of
the number of times a URL is seen.
- **An upsert is partial.** It carries the key and only the fields it knows: article fields, name
  fields, or `cluster_size`.
- **An empty value never overwrites a filled one.**
- **Timestamps keep the earliest value.** `first_seen_at` is the minimum over all sightings.
  `published_at` keeps the most trustworthy source first (GKG precise time, then Article List),
  and the earliest value within a source.
- **For text fields seen twice with different values** (title, description), the sighting with the
  earliest `first_seen_at` wins. Ties are broken by source file name. This choice is arbitrary, but
  deterministic.
- **`cluster_size` keeps the maximum.** A story only grows, so loading its size updates in any
  order gives the same final value.
- **The run report counts** the URLs seen more than once and how many of them changed a field.

### 4.5 Dedup: silver → gold

**Decided: incremental dedup.**
- Batches are processed in slot order.
- A state persisted between batches maps each recent `title_key` to its cluster, with the time the
  cluster was created.
- A new article either joins a cluster or opens one. Clusters already emitted are never
  recomputed: only their size grows. That update goes out in the gold of the current batch.

**Decided: the window uses the observation time (`first_seen_at`), not the publication time.**
This is the classic choice between ingestion time and event time.
- The observation time exists for every article; a precise publication time exists for 55 %.
  Elsewhere the "publication" date already falls back to the observation time.
- Batches are processed in observation order, so the window is always complete, with no late data
  to handle.
- The two times are close: GDELT sees an article a median 2.0–2.4 h after publication. That gap
  is negligible against 72 h.
- The publication time keeps the roles where it matters: recency in Ranking, and `is_stale`.

**Detail still Work in progress.** It gets its own design pass, because it is one of the deep
parts. The principles so far:

1. **Exact URL.** `url_norm` is the key, so a URL is stored once.
2. **Syndicated copies: the same dispatch, not the same topic.** An article joins a cluster when
   two conditions hold:
   - its `title_key` is identical to the cluster's;
   - it was seen by GDELT (`first_seen_at`) within **72 h of the cluster's first article**.

   Measured: 27–30 % of rows share a title key with another site, in clusters of up to 80 copies.
   The window is counted from the first article, not slid along the latest copy. A sliding window
   would chain a title that recurs every day into one endless cluster. 72 h is a starting value:
   copies arrive within hours (13 % of rows within 15 min, 25 % within 1 h, 33 % within 6 h 45,
   ≈ 35–40 % within a week).

   **Generic titles.** Titles that are too short or too generic ("Live updates", "Daily roundup")
   are not clustered on the title alone. The guard is to define; the spike ignored titles under
   25 characters. Status: Proposed.
3. **Same story, different headline.** Near-duplicates on title + description, for example with
   MinHash. The GKG names confirm a match: on title-duplicate pairs, persons and organizations
   overlap by Jaccard ≥ 0.5 in 91–93 % of cases, against 0.1 % on random pairs.

The output is `cluster_id`, `cluster_size` and a representative for each cluster. When a new
article joins an existing cluster, Sourcing emits an update of that cluster's size.

### 4.6 Enrich (gold)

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

**Acceptance of a full run.** Status: Proposed, thresholds derived from the 2026-12-18 measurements.

| Check | Threshold |
|---|---|
| GKG slots of the window | all `ok` (none in 13 days measured was missing) |
| Article List minutes | all resolved, as `ok` or `absent`; none `failed` |
| English articles per day | within ± 25 % of 137 k |
| Join rate (articles with names) | ≥ 60 % (72 % measured) |
| Keys | no duplicate `url_norm` in Storage |
| Replay | loading the gold batches into Storage in reverse order gives the same store (same content checksum) |

## 6. Make targets (Proposed)

| Target | Does |
|---|---|
| `make fetch` | Download the window into `data/bronze/`, batch by batch, using the fetch ledger |
| `make process` | bronze → silver → gold, batch by batch, in slot order |
| `make load` | Apply the gold upserts to Storage |
| `make snapshot` | Package the store, compute checksums |
| `make data` | Download the published snapshot from the GitHub Release (reviewer path) |

## 7. Output contract to Storage

The gold layer: one Parquet file of partial upserts per batch (Decided). Each upsert updates one
document per `url_norm`. Field list: Proposed, to align with [02-storage.md](02-storage.md).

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
4. The thresholds for boilerplate descriptions and the noise blocklist.
5. The near-duplicate method for dedup level 3, and its time window.
6. Whether to keep the spike's 30 queries and their labels as the seed of the evaluation set.
