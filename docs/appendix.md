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
| Integrity | md5 sent by the server, checked | same |
| Per day | 190 files, ≈ 130 MB, all languages | 96 files, ≈ 430 MB |
| Per week | ≈ 0.9 GB | ≈ 3 GB |
| Docs | [announcement](https://blog.gdeltproject.org/announcing-the-gdelt-article-list-rss-feed/) | [codebook](http://data.gdeltproject.org/documentation/GDELT-Global_Knowledge_Graph_Codebook-V2.1.pdf) |

`…` is `https://storage.googleapis.com/data.gdeltproject.org`: see the first trap below.

### Cleaning rules (silver)

| Field | Rule |
|---|---|
| `url_norm` | drop the scheme, lowercase host, strip `www.`, drop the fragment and the tracking parameters (`utm_*`, `fbclid`, `gclid`), strip the trailing `/` |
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
  time GDELT saw the article. The GKG has a precise publication time for 48 % of articles.
- **Some pages are seen in several slots,** each time with a new `date`. Keeping the first version keeps
  the earliest date.
- **Old articles reappear**, for example one from 2018 seen again on 2026-12-18. They are kept;
  when GDELT gives their old publication date, Ranking pushes them down.
- **Titles carry HTML entities**, and often a « - Site Name » suffix, removed before comparing
  titles.

### Backfill check

Older files have the same formats, and an article's names are still in the GKG file stamped at the end of its
slot. Slot 12:00 of two past days:

| Day | English articles | Found in the GKG of 12:00 | Found in the GKG of 12:15 |
|---|---|---|---|
| 2026-06-01 | 1,756 | 0 % | 65 % |
| 2020-06-01 | 3,732 | 1 % | 49 % |

The Article List starts between 2019-01-01 (no file) and 2020-01-01 (files present). The GKG has
96 of 96 slots on 2026-06-01.

## Storage

Measured before the build, on 1,000,000 documents, to choose the engine; the scripts are not in the repo. The real
base is larger: 1,515,078 articles with vectors of 512 numbers.

| Setup | |
|---|---|
| Machine | Apple M4, 10 cores, 16 GB, one query at a time |
| Documents | 193,764 real ones, and 806,236 made by mixing the titles and descriptions of real ones |
| Vectors | `potion-retrieval-32M`, reduced to 384 numbers |
| Queries | 329: 299 made from the first words of a real title, 30 on a topic |

### Engines compared

Each search returns 50 candidates, and BM25 reads 2 fields (3 for the chosen design).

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

### Vector precision and approximate indexes

Recall@50: the share of the true 50 closest vectors that is found, equal vectors counted as found.

| Storage | Recall@50 | k-NN p50 / p95 |
|---|---|---|
| float32, exact scan (numpy, all threads) | 1.000 | 30 / 36 ms |
| float16, exact scan | 1.000 | 73 ms one thread, blockwise |
| int8 (one global scale), exact scan | 0.994 | 29 / 32 ms (dequantized to f32 at startup) |
| usearch HNSW f16, M = 16, ef 64 / 128 / 256 / 512 / 1024 | 0.77 / 0.85 / 0.90 / 0.91 / 0.93 | 1.2 / 0.8 / 1.3 / 2.4 / 4.4 ms (p50) |
| LanceDB IVF_HNSW_SQ, default parameters | 0.92 (plain overlap) | 1.4 / 1.7 ms |

On the 299 title queries, the hybrid top 5 finds the article in 85 % of the cases with exact vectors, against
78 % with usearch at ef 128.
