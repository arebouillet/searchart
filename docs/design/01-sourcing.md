# 01 · Sourcing

Sourcing collects one week of English news, cleans it, groups the copies of the same dispatch and
hands the documents to Storage, 15 minutes of news at a time. Measurements and GDELT details are
in the [appendix](appendix.md#sourcing).

## 1. Two datasets compared, GDELT chosen

Two free news datasets were tested on the same day, 2026-12-18:
- **CC-NEWS** (Common Crawl): the full HTML of news pages.
- **GDELT**: a feed of the world's news, updated every 15 minutes. It comes as **two separate
  files**, joined by the article URL (§ 2): the *Article List* and the *GKG*.

| | GDELT | CC-NEWS |
|---|---|---|
| English articles per day | 137,000 | 66,000 |
| Download for one week | ≈ 4 GB | ≈ 85 GB |
| Text per article | title, short description, names found in the full text | full text |
| Good results in the top 5 of a keyword search | **74–78 %** | 68–73 % |

**GDELT is chosen.** With less text per article, a keyword search finds at least as many good
articles, for a download 20 times smaller.

**How the last row was measured.** 30 searches written from the day's news, before looking at the
data. The same keyword search on each dataset, top 5 kept. Each result judged relevant or not by
two LLMs that did not know its source. The range comes from the few results where they disagree.
Details and limits: [appendix](appendix.md#comparison-of-the-two-datasets).

## 2. GDELT: two files, one join key

| | Article List | GKG (Global Knowledge Graph) |
|---|---|---|
| Gives | title, short description, date, outlet | people, organizations and places found in the full text |
| Frequency | every 15 minutes: 1 to 3 small files, in the first minutes of the slot | every 15 minutes: one file, stamped at the end of the slot |
| Format | JSON lines, gzip | tab-separated, 27 columns, zip |
| Per 15 minutes | ≈ 1,400 English articles | ≈ 1,100 articles |
| **Join key** | `url` | `DocumentIdentifier`, the same URL |

**The join.** Both files carry the article URL. Sourcing normalizes it (lowercase host, no `www.`,
no tracking parameters) into `url_norm`, the key of every document. An article's GKG row is in the
GKG file stamped at the end of its slot. 74 % of the English articles get their names this way;
the others keep their title and description only.

**One article, both files.** A CNBC article of 2026-12-18:

| From the Article List | From the GKG, same URL |
|---|---|
| **Title:** Micron earnings test tech-fueled stock market rally | **People:** Jensen Huang, Howard Lutnick, Scott Bessent… |
| **Description:** Thursday's bumper tech-led rally in U.S. stock indexes is at risk from a sharp drop in Micron shares in extended trading. | **Organizations:** Nvidia, Intel, Broadcom, Deutsche Bank… |
| **Outlet, date:** CNBC, 2026-12-18 11:14 UTC | **Places:** United Kingdom, China, Iran… |

The title only talks about Micron. A search for *"Jensen Huang"* finds this article through the GKG
names alone.

## 3. Every 15 minutes

```mermaid
flowchart LR
    G["GDELT"] -->|"download"| BR[("<b>bronze</b><br/>files as downloaded")]
    BR -->|"English, clean,<br/>join on url_norm"| SI[("<b>silver</b>")]
    SI -->|"group copies"| GO[("<b>gold</b><br/>1 file per batch")]
    GO --> ST[("Storage")]
```

A **batch** is one 15-minute slot. For the slot starting at 12:00, it takes the Article List files
of 12:00–12:15 and the GKG file stamped 12:15. Sourcing then:
1. **bronze:** downloads the files and keeps them untouched;
2. **silver:** keeps the English articles, cleans titles and URLs, joins the GKG names on
   `url_norm`;
3. **gold:** groups the copies of the same dispatch into stories, and writes one file for Storage.

Gold also carries one embedding per article, of title + description ([Retrieval § 3](03-retrieval.md#3-embedding-model)).

**Copies.** A wire story is republished by many sites: 27–30 % of the articles share their title
with another one. Two articles are copies when their cleaned titles are identical and GDELT saw
both within 72 h of the first copy. Each story keeps its size, which Ranking can use.

The week is replayed batch by batch, in time order, the way a live pipeline would run.

**Any period can be replayed (backfill).** GDELT keeps all its files: the GKG since 2015, the
Article List since at least 2020. Changing the dates in the config rebuilds another period with the
same batches. Checked on two past days: same formats, and the GKG file is still the one stamped at
the end of the slot. Older periods get fewer names (appendix).

**One function per slot.** Raw ingestion is a single function, `ingest_slot(T)`: it downloads the
files of slot `T` into bronze and skips the files already there, so running it twice is safe. The
offline replay calls it for each slot of the week. The same function fits a DAG scheduled every
15 minutes: each run handles the slot that just ended, retrying until its GKG file is published,
and running the DAG over past dates is the backfill. No scheduler in the MVP.

## 4. What Storage receives

One Parquet file per batch. Each row inserts or updates (*upserts*) one document, keyed by
`url_norm`:

| Field | From |
|---|---|
| `url`, `title`, `description`, `outlet_name` | Article List |
| `published_at` | Article List, or the GKG when it has a more precise time |
| `names`, `persons`, `organizations`, `locations` | GKG |
| `first_seen_at` | the batch slot |
| `cluster_id`, `cluster_size` | grouping of copies |
| `embedding` | title + description, model chosen in Retrieval |

A batch waits for its GKG file, so each document arrives with all its fields at once. A later
batch only updates `cluster_size`, when a story gets new copies.

## 5. Decisions

Statuses are defined in the [README](README.md).

| # | Decision | Status |
|---|---|---|
| S1 | GDELT, Article List + GKG, joined by URL | Decided |
| S2 | English only | Decided |
| S3 | One full week (7 UTC days), set in the config: the last full week when the repo is shared, and anyone can rebuild another week | Decided |
| S4 | The week is replayed as 15-minute batches, in time order | Decided |
| S5 | Raw files always kept (bronze) | Decided |
| S6 | No crawling of article pages | Decided |
| S7 | One Parquet file of upserts per batch for Storage | Decided |
| S8 | A batch waits for its GKG file: each document arrives complete; only `cluster_size` is updated later | Decided |
| S9 | Copies grouped offline in Sourcing; Ranking shows one article per story | Decided |
| S10 | Three layers: bronze, silver, gold | Decided |
| S11 | Polars for transforms, Parquet files | Decided |
| S12 | Copies grouped incrementally, within 72 h of observation time | Decided |
| S13 | Raw ingestion is one idempotent function per slot, `ingest_slot(T)`, ready to run from a 15-minute DAG | Decided |
