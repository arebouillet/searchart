# 01 · Sourcing

Sourcing downloads one week of news from GDELT, cleans it, groups the copies of the same dispatch,
and hands the result to Storage, one 15-minute batch at a time.

## In short

- **GDELT** is a free, public feed of the news articles published worldwide, updated every 15
  minutes. We use two of its datasets, joined on the article URL:
  - the **Article List**: one line per article, with its title, a short description and a date;
  - the **GKG** (Global Knowledge Graph): the people, organizations and places that GDELT found
    in the article's full text.
- **A batch** is one 15-minute slot of GDELT files. The week is processed batch by batch, in time
  order, the way a live pipeline would consume it.
- **Three layers**, the usual bronze / silver / gold (medallion) layout:
  - **bronze**: the files exactly as downloaded, never modified;
  - **silver**: parsed and cleaned, English only, the two datasets joined by URL;
  - **gold**: copies of the same dispatch grouped into stories, ready for Storage.
- **The output** is one Parquet file of *upserts* per batch. An upsert inserts a document, or
  updates it when its key, the normalized URL, already exists.

```mermaid
flowchart LR
    G["GDELT<br/>storage.googleapis.com"] -->|"fetch, verify<br/>(fetch ledger)"| BR[("<b>bronze</b><br/>raw files as downloaded,<br/>by batch")]
    BR -->|"parse, clean, English,<br/>join (stateless)"| SI[("<b>silver</b><br/>partial records<br/>by url_norm")]
    SI -->|"dedup, enrich<br/>(stateful)"| GO[("<b>gold</b><br/>document upserts,<br/>1 file per batch")]
    GO -->|"load"| ST[("Storage")]
    RUN["run report"] -.- BR & SI & GO
```

## 1. Decisions

Statuses (Decided, Proposed, Work in progress) are defined in the [README](README.md).

| # | Decision | Status |
|---|---|---|
| S1 | One source, **GDELT**, through two of its datasets joined by URL: the **Article List** (title, description) and the **GKG 2.1** (names extracted from the full text) | Decided |
| S2 | English only | Decided |
| S3 | One week of news, taken once. The window (7 full UTC days) applies to the **collection slot**, that is when GDELT saw the article. It is fixed in the config and stated in the README | Decided (exact dates: open question 1) |
| S4 | The week is ingested as a replay of the source's 15-minute batches, as in production | Decided |
| S5 | Raw files are always kept as downloaded, grouped by batch, so every later step can be rerun without downloading again | Decided |
| S6 | No crawling of article pages: title, description and names are the indexed text | Proposed (measured: § 2) |
| S7 | Sourcing hands Storage **one Parquet file of upserts per batch**, keyed by the normalized URL | Decided |
| S8 | Upserts are partial and order-independent (merge rules in § 4.4) | Proposed |
| S9 | Dedup runs offline in Sourcing; collapsing duplicates at query time belongs to Ranking | Proposed |
| S10 | Three layers: **bronze** = the raw files as downloaded (always kept), then **silver** (stateless) and **gold** (stateful) (§ 4.0) | Decided |
| S11 | Polars for parsing and transforms, Parquet for silver and gold | Proposed |
| S12 | Dedup is **incremental**: batches are processed in slot order, against a state persisted between batches, with a **72 h window on the observation time** (§ 4.5) | Decided |

## 2. Why GDELT

Two free news sources were compared on the same day, 2026-12-18 UTC: GDELT and
[Common Crawl CC-NEWS](https://commoncrawl.org/blog/news-dataset-available), which archives the
full HTML of news pages.

| | GDELT (Article List + GKG) | CC-NEWS |
|---|---|---|
| English articles per day | 137,460 | 66,145 |
| Download for one week | ≈ 4 GB | ≈ 85 GB |
| Text per article | title, short description (93 % of articles), names from the full text (74 %) | full text |
| Copies of the same dispatch on other sites | 27–30 % of articles | ≈ 2 % |
| Licence | free, commercial use included, with citation ([terms](https://www.gdeltproject.org/about.html)) | the text stays the publishers' ([terms](https://commoncrawl.org/terms-of-use)) |
| **Search quality with this dataset**, best variant (see below) | **74–78 %** | 68–73 % |

GDELT gives less text per article, but a plain keyword search finds at least as many good articles
with it, for a download 20 times smaller.

### How well each dataset serves search

The question: with the text each source gives, does a simple keyword search return the right
articles?

1. **Write the searches first.** 30 searches, taken from news of that day found on the web, for
   example *"Strait of Hormuz ship attacks Iran"*, *"Apple Micron memory chip deal"* or *"Luigi
   Mangione sentenced"*. They were written before looking at either source, so they could not be
   tuned to one of them.
2. **Search both sources the same way.** The day's articles of each source go into the same
   keyword search engine (SQLite full-text search with BM25, the standard keyword ranking). For
   each search, keep the first 5 results. Copies with the same title count once, otherwise one
   dispatch republished by 10 sites would fill the 5 places.
3. **Judge each result.** The question asked: *is this article about the search's topic, not just
   mentioning it?* Two LLMs, Claude Haiku and Claude Sonnet, answered it for each of the 428
   articles, without knowing which source they came from. They agree on 95 % of them.
4. **Score.** The score is the share of relevant results in the top 5 (precision at 5). 30
   searches × 5 results = 150 results per variant. GDELT title + description: 111 to 117 relevant,
   so 74–78 %.

**Why a range.** On the 22 articles where the judges disagree or are unsure, the low end counts
the result as wrong and the high end as right. The true value lies in between.

**Each variant: the text that was searched.**

| Text searched | GDELT | CC-NEWS |
|---|---|---|
| Title + description | **74–78 %** | 65–69 % |
| Plus the GKG names (GDELT) or the full text (CC-NEWS) | 73–78 % | 68–73 % |

GDELT does as well or better than CC-NEWS full text on 25 of the 30 searches.

**Limits.**
- One day only.
- The judges are LLMs, not yet checked against a human sample.
- The judges saw the title and description, not the whole page.
- It measures whether the 5 results are good, not whether every good article was found (recall).

The experiment code was throwaway and is not in the repo. Its method and numbers are recorded here.

**What the GKG names add.** They do not change the score above. They matter for searches on a
person: *"Jensen Huang"* finds 125 articles on title and description, 656 with the names. Checked
on the page, the name is really there in 24 of 26 articles. Some of these articles only mention the
person in the body: for *"Umar Kremlev"*, the names find *"European Union Hits Donald Trump Jr.'s
Wedding Benefactor With Sanctions"*, whose title never names him.

## 3. Inputs

### 3.1 One article, as each dataset gives it

A CNBC article of 2026-12-18. Fields we do not use are left out.

**Article List**: file `20261218120200.gal.json.gz`, one JSON line per article.

```json
{
  "date": "2026-12-18T11:14:04.000Z",
  "url": "https://www.cnbc.com/2026/12/18/micron-earnings-tech-stock-market.html",
  "domain": "cnbc.com",
  "outletName": "CNBC",
  "title": "Micron earnings test tech-fueled stock market rally",
  "desc": "Thursday's bumper tech-led rally in U.S. stock indexes is at risk from a sharp drop in Micron shares in extended trading.",
  "lang": "en",
  "author": ""
}
```

**GKG**: file `20261218121500.gkg.csv.zip`, one tab-separated row of 27 columns per article.

| Column | Value (trimmed) | What we do with it |
|---|---|---|
| `DocumentIdentifier` | the same CNBC URL | join key with the Article List |
| `V1Persons` | jensen huang; howard lutnick; scott bessent; sanjay mehrotra; john lewi; … | names, searchable |
| `V1Organizations` | nvidia; intel; broadcom; deutsche bank; nasdaq; congress on jan; … | names, searchable |
| `V2.1AllNames` | Commerce Secretary Howard Lutnick; Treasury Secretary Scott Bessent; Jensen Huang; Wall Street; … | names, searchable |
| `V1Locations` | United Kingdom; Ukraine; China; Iran | stored |
| `V1Themes` | EPU_POLICY_INTEREST_RATES; TAX_FNCACT_SECRETARY | stored, too noisy to rank on |
| `V1.5Tone` | −0.45, slightly negative | stored |
| `V2ExtrasXML` | page title, page links; no precise publication time for this article | `PAGE_PRECISEPUBTIMESTAMP` when present |

**What the example shows.**
- The title and description only talk about Micron. The names add what the full article covers:
  a search for *"Jensen Huang"* finds this article only through them.
- The names are extracted by a machine and imperfect: "congress on jan" and "john lewi" are
  errors.
- The Article List `date` (11:14) is earlier than its file (12:02): here it is the publication
  time, not the time GDELT saw the article.

### 3.2 What arrives every 15 minutes

Measured over the 96 slots of 2026-12-18, medians, for the slot starting at 12:00:

| When | What GDELT publishes | Volume |
|---|---|---|
| 12:01–12:02 | 1 to 3 Article List files | ≈ 1.4 MB: ≈ 4,900 articles in all languages, ≈ 1,400 in English |
| 12:15 | the GKG file stamped 12:15, about the same articles | ≈ 4.6 MB: ≈ 1,100 rows, matching ≈ 1,070 of the English articles above (74 %) |

What Sourcing does with that slot, in short:
1. **Download** the files and keep them untouched (bronze, § 4.1).
2. **Read** the Article List, keep the English lines, clean titles and URLs (silver, § 4.2–4.3).
3. **Join** the GKG on the URL: 3 English articles in 4 get their names (§ 4.4).
4. **Group the copies** of the same dispatch: about 1 article in 10 repeats the title of another
   article of the same slot, and more copies come in the next hours (gold, § 4.5).
5. **Write** one gold file and hand it to Storage (§ 7).

### 3.3 Files and formats

| | Article List | GKG 2.1 |
|---|---|---|
| URL | `https://data.gdeltproject.org/gdeltv3/gal/YYYYMMDDHHMMSS.gal.json.gz` | `https://data.gdeltproject.org/gdeltv2/YYYYMMDDHHMMSS.gkg.csv.zip` |
| Cadence | one file per minute, clustered in the minutes after each quarter hour; a minute without a file returns 404 | one file every 15 minutes |
| Format | JSON lines, gzip | tab-separated, no quoting, zip |
| Fields used | url, domain, outletName, title, desc, lang, date, author | DocumentIdentifier (url), V2.1AllNames, V1Persons, V1Organizations, V1Locations, V1Themes, V1.5Tone, V2.1Quotations, extras: PAGE_TITLE, PAGE_PRECISEPUBTIMESTAMP |
| Integrity | none published; gzip and JSON validated on read | size and md5 listed in `masterfilelist.txt` |
| Measured on 2026-12-18 | 190 files, 128 MB (all languages) | 96 files, ≈ 430 MB |
| Documentation | [announcement](https://blog.gdeltproject.org/announcing-the-gdelt-article-list-rss-feed/) | [codebook](http://data.gdeltproject.org/documentation/GDELT-Global_Knowledge_Graph_Codebook-V2.1.pdf) |

### 3.4 Traps measured during the study
- **The CDN caches 404s for an hour.** `data.gdeltproject.org` sits behind a cache. A request made
  a minute before a file is published caches the 404, and the file then stays invisible to everyone
  for an hour. Read from `storage.googleapis.com/data.gdeltproject.org/...` instead, which has no
  such cache.
- **The manifest runs ahead of the CDN.** The GKG manifest (`lastupdate.txt`, the list of published
  files with their size and md5) can list files that the CDN still answers with 404. Over 13 days,
  no 15-minute slot was actually missing.
- **The Article List has no manifest.** Its files are found by trying each minute, a 404 meaning
  no file.
- **The `date` field mixes two meanings.** It is the publication time when GDELT found one, else
  the time GDELT first saw the article.
- **Old articles reappear.** For example, an article from 2018 was re-seen on 2026-12-18.
- **Titles carry HTML entities**, and often a « - Site Name » suffix.

## 4. Pipeline

The diagram is in [In short](#in-short).

**A batch is one 15-minute slot** `T`. It holds the Article List files stamped within
`[T, T + 15 min)` and the GKG file stamped `T + 15 min`, which describes the same articles: on
2026-12-18, all the Article List articles found in the GKG but one were in that file. The slot is
assigned when a file lands in bronze, so a bronze batch is self-contained and can be replayed on
its own. If a GKG file is late or missing, the merge rules (§ 4.4) let its names arrive with a
later batch.

**An article's observation time, `first_seen_at`,** is the slot in which GDELT first listed it. It
is the time used by the date window (S3) and by dedup (§ 4.5).

### 4.0 Layers (Decided)

| Layer | Content | Granularity | Rule |
|---|---|---|---|
| **bronze** | The raw files exactly as downloaded (`.gz`, `.zip`), all languages | `data/bronze/slot=<T>/{gal,gkg}/` (`gal` = Article List) | Never modified; checksum in the fetch ledger |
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

- Silver reads the raw files of a batch directly. Parsing is cheap: under 25 s for a whole day of
  both datasets in the study.
- Malformed lines are counted and skipped, never fatal.
- Article List rows outside `lang == "en"` are dropped.
- The silver schema is versioned.

### 4.3 Clean and normalize (silver)

| Field | Rule | Status |
|---|---|---|
| `url_norm` (primary key) | Lowercase host, strip `www.`, drop the fragment and tracking parameters (`utm_*`, `fbclid`, `gclid`…), strip the trailing `/` | Proposed |
| `title` | HTML-unescape and trim. The display title stays as published | Proposed |
| `title_key` | Lowercase, strip the « - Site Name » suffix, collapse punctuation. Used by dedup | Proposed |
| `description` | HTML-unescape. Emptied when the same text appears on many URLs of one domain, like a site slogan (boilerplate) | Proposed; threshold to measure |
| `published_at` | The GKG precise publication time, else the Article List `date`. `published_at_source` records which one | Proposed |
| `is_stale` | `first_seen_at − published_at > 72 h`: an old article that resurfaced, like the 2018 one. A separate threshold from the dedup window. Kept, and flagged for Ranking. Measured: GDELT sees an article a median 2.0–2.4 h after publication, 87–91 % within 6 h, and 1.1 % more than 7 days later | Proposed |
| Noise | Measure first, then a short, justified domain blocklist (betting promotion pages showed up in the source comparison) | Work in progress |

### 4.4 Join: Article List ↔ GKG (silver)

- **Measured coverage.** 74 % of the English Article List articles of 2026-12-18 have a GKG row,
  all but one in the GKG file of their batch (§ 4). The rest keep empty names.
- **The two sides can still arrive apart**, when a GKG file is late or missing. Sourcing emits two
  kinds of upserts keyed by `url_norm`:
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
- **`cluster_size` (the number of copies of a story, § 4.5) keeps the maximum.** A story only
  grows, so loading its size updates in any order gives the same final value.
- **The run report counts** the URLs seen more than once and how many of them changed a field.

### 4.5 Dedup: silver → gold

**In one sentence.** Two articles are copies of the same dispatch when their cleaned titles are
identical and GDELT saw both within 72 h of the first copy. Each group of copies is a *story*
(cluster), with an id, a size and one representative article.

**How it runs (Decided).**
- Batches are processed in slot order.
- A state kept between batches maps each recent `title_key` to its story.
- A new article joins a story or opens a new one. A story already sent to Storage is never
  recomputed: only its size grows, and the new size goes out in the gold of the current batch.

**Which time (Decided): the observation time, not the publication time.** In streaming terms,
ingestion time rather than event time.
- Every article has an observation time; only 55 % have a precise publication time.
- Batches arrive in observation order, so no late article can land in a window already closed.
- The two times are close: GDELT sees an article a median 2.0–2.4 h after publication, small
  against 72 h.
- The publication time is still used where it matters: recency in Ranking, and `is_stale`.

**The three levels.** The details get their own design pass.

| Level | Catches | Rule | Status |
|---|---|---|---|
| 1. Same URL | the same page seen twice | `url_norm` is the key, so a page is stored once | Decided |
| 2. Same dispatch | a wire story republished by other sites | identical `title_key`, seen within 72 h of the story's first article | Decided; generic-title guard Proposed |
| 3. Same story, other headline | two outlets writing up the same event | near-duplicate title + description (for example MinHash), confirmed by shared names | Work in progress |

**Measured for level 2.**
- 27–30 % of articles share their title with another site, up to 80 copies of one dispatch.
- Copies arrive fast: 13 % of articles within 15 min, 25 % within 1 h, 33 % within 6 h 45,
  ≈ 35–40 % within a week. 72 h is a safe starting value, to check on the real week.
- The 72 h count from the story's first article. If they restarted at each new copy, a title that
  comes back every day would chain into one endless story.
- Generic titles ("Live updates", "Daily roundup") are not grouped on the title alone. The guard is
  to define; the experiment ignored titles under 25 characters.

**Measured for level 3.** Two copies of the same dispatch share at least half of their people and
organizations in 91–93 % of cases, against 0.1 % for two random articles. The names can therefore
confirm a match.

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
| Join rate (articles with names) | ≥ 60 % (74 % measured) |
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
- **Crawling article pages.** The source comparison (§ 2) shows that title + description + names
  do as well as the full text. Crawling would also mean fetching ≈ 1 M pages, some of them blocked
  or paywalled: on a sample of 40 pages, 75 % could be fetched.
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
6. Whether to keep the 30 searches of § 2 and their judgments as the seed of the evaluation set.
