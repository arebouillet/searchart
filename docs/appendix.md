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

Measured on 2026-12-18, 30 searches, top 5 per search, so 150 results per row and dataset below. 428 distinct
articles judged by Claude Haiku and Claude Sonnet, blind to the dataset. They disagree or are unsure
on 22 of them: the low end of each range counts those as not relevant, the high end as relevant.

| Text searched | ✅ **GDELT** | CC-NEWS |
|---|--:|--:|
| Title + description | **74–78 %** | 65–69 % |
| Plus the GKG names (GDELT) or the full text (CC-NEWS) | **73–78 %** | 68–73 % |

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

**Pages that are not articles** are dropped (`not_an_article`), 75,157 of the 1.84M English lines of the snapshot, 4 %:
- a URL with a listing folder (`/tag/`, `/topic/`, `/author/`, `/category/`, `/search/`, `/archive/`…) followed by a
  short name;
- a homepage;
- a title such as `Tag: …`, `… Archives` or `Search Results`.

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

Times are medians. *Hybrid* is one full search, words and vectors. *Add a slot* is the time to write one more slot and update
the indexes.

| Engine | Files | Size | Words | Vectors | Hybrid | Add a slot | Verdict |
|---|--:|--:|--:|--:|--:|--:|---|
| ✅ **SQLite + exact scan in numpy** | **1** | **1.5 GiB** | **19 ms** | **29 ms** | **50 ms** | **0.4 s** | **chosen** |
| SQLite + sqlite-vec (int8) | 1 | 1.0 GiB | 12 ms | 267 ms | 282 ms | 0.2 s | slow on vectors |
| SQLite + sqlite-vec (float32) | 1 | 2.1 GiB | 12 ms | 270 ms | 290 ms | 0.2 s | slow on vectors, over the 2 GiB of a Release file |
| SQLite + usearch | 2 | 1.4 GiB | 13 ms | 0.6 ms | 15 ms | 0.8 s | misses some of the best results |
| Tantivy + usearch + SQLite | 44 | 1.4 GiB | 0.6 ms | 0.6 ms | 2.3 ms | 1.0 s | the same, and several stores to keep in step |
| LanceDB | 124 | 2.3 GiB | 1.8 ms | 1.4 ms | 9.4 ms | 1.5 s | misses some, 124 files |
| DuckDB | 1 | 3.3 GiB | 38 ms | 5 ms | 43 ms | 3.7 s | grew to 12.7 GiB after 5 slots |

The chosen design indexes 3 text fields for the words, the others 2.

### Vector precision and approximate indexes

*Best results found* is the recall: the share of the true 50 closest vectors that the search returns.

| Storage | Best results found | Time |
|---|--:|--:|
| ✅ **one-byte integers, exact scan** | **99.4 %** | **29 ms** |
| float32, exact scan | 100 % | 30 ms |
| float16, exact scan | 100 % | 73 ms |
| usearch (HNSW), fastest to most precise setting | 77 to 93 % | 1 to 4 ms |
| LanceDB (HNSW), default settings | 92 % | 1.4 ms |

On the 299 title queries, the hybrid top 5 finds the article in 85 % of the cases with exact vectors, against
78 % with usearch at ef 128.
