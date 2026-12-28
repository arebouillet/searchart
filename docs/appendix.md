[← README](../README.md) · [Setup](setup.md) · [Usage](usage.md) · [Sourcing](01-sourcing.md) · [Storage](02-storage.md) · [Retrieval](03-retrieval.md) · [Ranking](04-ranking.md) · [Evaluation](05-evaluation.md) · **Appendix**

# Appendix

Details for readers who want to dig further: [glossary](#glossary),
[one article end to end](#one-article-end-to-end), [sourcing](#sourcing), [storage](#storage).

## Glossary

| Term | Meaning |
|---|---|
| Slot, batch | 15 minutes of GDELT files, the unit of processing |
| bronze, silver, gold | the raw files; the clean articles; the articles grouped into stories |
| `url_norm` | the normalized article URL, the key of every article |
| Story | the copies of one dispatch, republished by several sites; they share a `cluster_id` |
| Full-text index (FTS) | for each word, the articles that contain it. SQLite's is called FTS5 |
| BM25 | the formula that ranks those articles: rare words weigh more, repetition counts less and less, a word in a short field weighs more |
| Embedding, vector | a list of numbers that stands for the meaning of a text; close meanings give close numbers |
| Cosine | how close two vectors are, 1 being the same direction |
| Cross-encoder, reranker | a small model that reads a query and an article together and scores how well one answers the other |
| RRF (reciprocal rank fusion) | merges two ranked lists by position, without comparing their scores |
| HNSW | an approximate vector index: faster, but it misses some results |
| Recall | the share of the true best results that a search finds |
| p50, p95 | the time under which 50 %, or 95 %, of the queries answer |

## One article, end to end

An AP dispatch on the Bank of Japan, published by The Gazette on 18 December:

| Step | What happens to it |
|---|---|
| bronze | A line of the Article List gives its title, description and site. A line of the GKG, another file, gives the names in its text: *Kazuo Ueda, Toyota Motor…* |
| silver | The two lines are joined on the cleaned URL. The GKG also gives the exact publication time, 07:43, where the Article List only had 08:01 |
| gold | Its title is already known from another site: it joins that story, which has 4 copies after this slot and 9 in the end |
| `searchart.db` | Its words enter the full-text index, its meaning becomes a vector of 512 numbers |
| `/search` | `bank of japan raises interest rates` returns it 4th, and its 8 copies are left out |

## Sourcing

### Comparison of the two datasets

Measured on 2026-12-18, 30 searches, top 5 per search, so 150 results per variant. 428 distinct
articles judged by Claude Haiku and Claude Sonnet, blind to the dataset. They disagree or are unsure
on 22 of them: the low end of each range counts those as not relevant, the high end as relevant.

| Text searched | GDELT | CC-NEWS |
|---|---|---|
| Title + description | **74–78 %** | 65–69 % |
| Plus the GKG names (GDELT) or the full text (CC-NEWS) | 73–78 % | 68–73 % |

- GDELT does as well or better than CC-NEWS full text on 25 of the 30 searches.
- **The GKG names** do not change these scores, but they matter for searches on a person:
  *"Jensen Huang"* finds 125 articles on title and description, 656 with the names. The name is
  really on the page in 24 of 26 articles checked.
- **Limits:** one day; LLM judges not yet checked against a human; judges saw title and
  description only; recall not measured. The experiment code was throwaway and is not in the repo.

### GDELT files

| | Article List | GKG 2.1 |
|---|---|---|
| URL | `…/gdeltv3/gal/YYYYMMDDHHMMSS.gal.json.gz` | `…/gdeltv2/YYYYMMDDHHMMSS.gkg.csv.zip` |
| Fields used | url, domain, outletName, title, desc, lang, date | DocumentIdentifier, V2.1AllNames, V1Persons, V1Organizations, V1Locations, PAGE_PRECISEPUBTIMESTAMP |
| Integrity | none published | size and md5 in `masterfilelist.txt` |
| Per day | 190 files, ≈ 130 MB, all languages | 96 files, ≈ 430 MB |
| Per week | ≈ 0.9 GB | ≈ 3 GB |
| Docs | [announcement](https://blog.gdeltproject.org/announcing-the-gdelt-article-list-rss-feed/) | [codebook](http://data.gdeltproject.org/documentation/GDELT-Global_Knowledge_Graph_Codebook-V2.1.pdf) |

`…` is `https://storage.googleapis.com/data.gdeltproject.org`: see the first trap below.

### Cleaning rules (silver)

| Field | Rule |
|---|---|
| `url_norm` | lowercase host, strip `www.`, drop the fragment and the tracking parameters (`utm_*`, `fbclid`, `gclid`), strip the trailing `/` |
| `title` | HTML entities decoded and trimmed; stored as published, without the lowercasing used to compare titles |
| `names` | from `V2.1AllNames`: character offsets and duplicates removed, joined as text for BM25 |
| English | Article List rows with `lang` = `en` |
| Pages that are not articles | dropped as `not_an_article`: a URL with a listing folder (`/tag/`, `/topic/`, `/author/`, `/category/`, `/search/`, `/archive/`…) followed by a short name, a homepage, or a title such as `Tag: …`, `… Archives`, `Search Results`. 75,157 of the 1.84M English lines of the snapshot, 4 % |

### GDELT traps

- **The CDN caches 404s for an hour.** On `data.gdeltproject.org`, a request made just before a
  file is published caches the 404, and the file stays invisible for an hour. Read from
  `storage.googleapis.com/data.gdeltproject.org` instead.
- **The Article List has no manifest.** Its files are found by trying each minute of the slot; a
  404 means no file that minute.
- **The `date` field mixes two meanings:** the publication time when GDELT found one, else the
  time GDELT saw the article. The GKG has a precise publication time for 55 % of articles.
  On 2026-12-18, `published_at_source` splits the English articles into 41 % `gkg`, 16 % `gdelt`
  and 43 % `seen`.
- **Pages seen again:** 50 558 URLs (6 %) appear in several slots, 2.8 times on average, 91 % of
  them without a GKG row. Most are author, home or listing pages that GDELT visits every day, each
  visit with a new `date`. Keeping the first version keeps the earliest date.
- **Old articles reappear**, for example one from 2018 seen again on 2026-12-18. They are kept;
  their old publication date lets Ranking push them down.
- **Titles carry HTML entities**, and often a « - Site Name » suffix, removed before comparing
  titles.
- **Some sites publish promotion pages** (betting, for example). A short domain blocklist may be
  needed, after measuring on the real week.

### Measurements behind the design

| What | Value, 2026-12-18 |
|---|---|
| Delay between publication and GDELT seeing it | median 2.0–2.4 h, 87–91 % within 6 h |
| Articles sharing their title with another site | 27–30 %, up to 80 copies |
| When copies arrive, as a share of all articles | 13 % within 15 min, 25 % within 1 h, 33 % within 6 h 45, ≈ 35–40 % within a week |
| Copies of a dispatch sharing at least half their people and organizations | 91–93 %, against 0.1 % for two random articles |
| English articles found in the GKG of the same batch | 74 %, all but one of them in the file stamped at the end of the slot |
| Article pages that could be fetched, on a sample of 40 | 75 % |

**Backfill check**, slot 12:00 of two past days: Article List files of 12:00–12:15 against the GKG
files stamped 12:00 and 12:15.

| Day | English articles | Found in the GKG of 12:00 | Found in the GKG of 12:15 |
|---|---|---|---|
| 2026-06-01 | 1,756 | 0 % | 65 % |
| 2020-06-01 | 3,732 | 1 % | 49 % |

The Article List starts between 2019-01-01 (no file) and 2020-01-01 (files present). The GKG has
96 of 96 slots on 2026-06-01.

## Storage

Labels: **M** = measured on 2026-12-19, **E** = estimated, **A** = assumed, **D** = from a
documentation page (URL given).

### Setup (M)

| Item | Value |
|---|---|
| Machine | Apple M4, 10 cores, 16 GB. One query at a time, after a warm-up of 20 queries |
| Corpus | 1,000,000 docs: 193,764 real (GDELT Article List, English, 18/12, plus one day of CC-NEWS) and 806,236 synthetic (the title of one real doc, the description of another, a random time in the week) |
| Vectors | model2vec `potion-retrieval-32M` (512 d), randomly projected to 384 d, L2-normalized |
| Queries | 329: 299 known-item (the first 2–4 content words of a real title) and 30 topical |
| Incremental test | Bulk load of 984,708 docs, then the 20 last real GDELT 15-minute files replayed one by one, about 795 rows each, 30 of them updates of URLs already loaded. Then the last file replayed again |
| Versions | Python 3.14.10, SQLite 3.54.1, sqlite-vec 0.1.9, usearch 2.26.6, DuckDB 2.0.1, LanceDB 0.42.1 (pylance 15.0.0), tantivy-py 0.27.0, numpy 2.5.5, Polars 2.2.0 |

Two limits:
- The synthetic docs repeat real titles, about 4 copies per title. This inflates duplicates in a
  top 5, and the clusters used here are exact normalized titles.
- The GKG names are synthetic, 12 per doc. Every number must be measured again on the real week.

### Options compared at 1M docs (M; 2 BM25 fields, each search returns 50 candidates)

| Option | Files | Size | Build | BM25 p50/p95 | k-NN p50/p95 | Hybrid p50/p95 | Hybrid with date filter | k-NN recall* | One batch: write + index upkeep |
|---|---|---|---|---|---|---|---|---|---|
| SQLite FTS5 + sqlite-vec f32 | 1 | 2,122 MiB (> 2 GiB) | 55 s | 12 / 36 ms | 270 / 277 ms | 290 / 319 ms | 236 / 272 ms | 0.98 | 180 ms + 2 ms |
| SQLite FTS5 + sqlite-vec int8 | 1 | 1,037 MiB | 25 s | 12 / 37 ms | 267 / 275 ms | 282 / 309 ms | 216 / 252 ms | 0.97 | 157 ms + 1 ms |
| SQLite FTS5 + usearch HNSW f16 | 2 | 1,472 MiB | 111 s | 13 / 37 ms | 0.6 / 0.9 ms | 15 / 41 ms | 23 / 57 ms | 0.83 | 230 ms + 567 ms (save) |
| Tantivy + usearch + SQLite | 44 | 1,440 MiB | 116 s | 0.6 / 1.6 ms | 0.6 / 0.9 ms | 2.3 / 4.9 ms | 2.1 / 3.5 ms | 0.83 | 419 ms + 548 ms |
| LanceDB (IVF_HNSW_SQ) | 124 | 2,313 MiB | 149 s | 1.8 / 2.9 ms | 1.4 / 1.7 ms | 9.4 / 11.3 ms (built-in: 6.6 / 8.0) | 38 / 41 ms | 0.92 | 44 ms + 1,505 ms (optimize) |
| DuckDB FTS + VSS HNSW | 1 | 3,349 MiB → 12,962 MiB after 5 batches | 148 s | 38 / 51 ms | 5 / 14 ms | 43 / 52 ms | 159 / 191 ms | 0.82 | 1,827 ms + 1,880 ms (checkpoint) |
| **Chosen:** SQLite FTS5 (3 fields) + int8 vectors, exact numpy scan | 1 | 1,489 MiB (678 MiB zstd) | ≈ 25 s (sum of the steps) | 19 / 56 ms | 29 / 32 ms | 50 / 86 ms | 60 / 109 ms | 0.994 | 418 ms for 1,000 rows, all included |

\* Plain overlap with the exact top 50. It counts tied vectors (copies) as misses, which is why
even the exact f32 scan scores 0.98. Recall counted with ties is in the next table.

Every option passed the same checks (M): loading a batch twice leaves the counts unchanged; the
cluster sizes are right; 92 to 100 % of the replayed docs come back in the top 10 of each search.
Filtered k-NN on a domain with 417 docs returned the full 50 hits in every option; DuckDB took
406 ms for it.

### Vector precision and index: recall@50 counted with ties, 1M docs (M)

| Storage | Recall@50 | k-NN p50 / p95 |
|---|---|---|
| float32, exact scan (numpy, all threads) | 1.000 | 30 / 36 ms |
| float16, exact scan | 1.000 | 73 ms one thread, blockwise |
| int8 (one global scale), exact scan | 0.994 | 29 / 32 ms (dequantized to f32 at startup) |
| usearch HNSW f16, M = 16, ef 64 / 128 / 256 / 512 / 1024 | 0.77 / 0.85 / 0.90 / 0.91 / 0.93 | 1.2 / 0.8 / 1.3 / 2.4 / 4.4 ms (p50) |
| LanceDB IVF_HNSW_SQ, default parameters | 0.92 (plain overlap) | 1.4 / 1.7 ms |

On the known-item check, the hybrid top 5 finds the target in 85 % of the queries with exact
vectors, against 78 % with usearch at ef 128 (M).

### Chosen design, write and read paths at 1M (M)

| Measure | Value |
|---|---|
| 1,000 rows from one batch: upsert of docs, vectors and clusters | 418 ms |
| Same rows loaded again | row, FTS and vector counts unchanged; FTS5 `integrity-check` passes (5.4 s) |
| Cluster size kept in each `docs` row instead of the `clusters` table | 436 ms per batch (SQLite). This is why `clusters` holds one row per story |
| Startup: load 1M int8 vectors into RAM | 1.6 s, 1.5 GB as f32 |
| Hybrid, time per step (p50 / p95) | BM25 19 / 56 ms, k-NN 29 / 32 ms, fusion + fetch + collapse 0.3 / 0.4 ms |
| Slowest BM25 queries | OR queries on common words (max 140 ms) |
| Top 5 with at least two copies of one story, without collapse | 269 of 329 queries (pessimistic corpus) |
| With collapse: queries left with fewer than 5 results, searches of 50 / 100 / 200 | 23 / 13 / 7 of 329 |
| Known-item success@5, hybrid with collapse | 0.896 |
| Packaging | zstd −10 in 12 s → 678 MiB; sha256 in 1.4 s; decompression in 1.4 s |

The known-item check needs no labels: the target is the doc the query was cut from. It catches
broken plumbing but says nothing about relevance. On BM25 alone, known-item success@5 is 0.933 for
SQLite FTS5, 0.903 for Tantivy, 0.856 for DuckDB and 0.853 for LanceDB (M).

**Polars as a store** (probe, M): exact k-NN over a RAM matrix in 38 / 45 ms, but a keyword
scan without an index takes 128 / 150 ms and is not BM25, and each batch rewrites the whole
Parquet file (1.1 s). It fits the offline pipeline, not the store.

### Facts from documentation (D)

| Fact | Source |
|---|---|
| FTS5 `bm25()`: k1 = 1.2 and b = 0.75 are hard-coded; one weight per column as extra arguments | https://www.sqlite.org/fts5.html#the_bm25_function |
| FTS5 external content tables, kept in step by triggers | https://www.sqlite.org/fts5.html#external_content_tables |
| DuckDB VSS: HNSW persistence is experimental, WAL recovery is not implemented, the whole index is written at each checkpoint, f32 only, the index must fit in RAM | https://duckdb.org/docs/2.0/core_extensions/vss.html |
| DuckDB FTS: stale after changes unless created with `incremental = 1` | https://duckdb.org/docs/2.0/core_extensions/full_text_search.html |
| sqlite-vec: ANN (rescore, DiskANN, IVF) only in 0.1.10 alphas (last one 2026-05-18); stable 0.1.9 is brute force | https://github.com/asg017/sqlite-vec/releases |
| `compression.zstd` is in the standard library of Python 3.14 (import checked, M) | https://docs.python.org/3.14/library/compression.zstd.html |

### Estimates and assumptions

| Item | Value | Label |
|---|---|---|
| Real week, every copy indexed | ≈ 960k docs, so sized for 1M | A, from Sourcing |
| Storage writes for a week of batches | 672 × ≈ 0.6 s ≈ 7 min, embeddings excluded | E |
| Exact scan time | grows with the doc count: ≈ 150 ms at 5M | E |
| Real GKG names | file size and BM25 latency move with their length | A, to measure |
| Python builds on Linux ship FTS5 | checked on macOS; the API checks at startup | A |

The benchmark scripts were throwaway and are not in the repo.
