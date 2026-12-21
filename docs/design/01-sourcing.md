# 01 · Sourcing

Sourcing collects English news over the dates set in the config (12 to 21 December 2026 in the snapshot),
cleans it, groups the copies of the same dispatch and hands the documents to Storage, 15 minutes of
news at a time. Transforms use Polars; silver and gold are Parquet files. Measurements and GDELT details are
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
| Good results in the top 5 of a keyword search, on all the text above | **73–78 %** | 68–73 % |

**GDELT is chosen.** With less text per article, a keyword search finds at least as many good
articles, for a download 20 times smaller. Article pages are not crawled.

**How the last row was measured.** 30 searches written from the day's news, before looking at the
data. The same keyword search on each dataset, top 5 kept. Each result judged relevant or not by
two LLMs that did not know its dataset. The range comes from the few results where they disagree.
Details and limits: [appendix](appendix.md#comparison-of-the-two-datasets).

## 2. GDELT: two files, one join key

| | Article List | GKG (Global Knowledge Graph) |
|---|---|---|
| Gives | title, short description, date, outlet | people, organizations and places found in the full text |
| Frequency | every 15 minutes: 1 to 3 small files within the slot, found by trying each minute | every 15 minutes: one file, stamped at the end of the slot |
| Format | JSON lines, gzip | tab-separated, 27 columns, zip |
| Per 15 minutes | ≈ 1,400 English articles | ≈ 1,100 articles |
| **Join key** | `url` | `DocumentIdentifier`, the same URL |

**The join.** Both files carry the article URL. Sourcing normalizes it (lowercase host, no `www.`,
no tracking parameters; [rules](appendix.md#cleaning-rules-silver)) into `url_norm`, the key of every document. An article's GKG row is in the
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
2. **silver:** keeps the English articles, drops the pages that only list articles (tag, author,
   archive and search pages, homepages: 4 % of the lines), cleans titles and URLs, joins the GKG
   names on `url_norm`;
3. **gold:** groups the copies of the same dispatch into stories, adds one embedding per article
   (title + description, [Retrieval § 3](03-retrieval.md#3-embedding-model)), and writes one file
   for Storage.

**Copies.** A wire story is republished by many sites: 27–30 % of the articles share their title
with another one. The rules:
- **Two articles are copies** when their cleaned titles are identical (HTML entities decoded,
  « - Site Name » suffix removed, lowercased, punctuation collapsed) and GDELT saw both within 72 h
  of the story's first copy. Titles under 25 characters are never grouped.
- **A story's `cluster_id`** is the `url_norm` of its first copy; `cluster_size` counts the copies
  seen so far.
- **Gold keeps the stories of the last 72 h** in a state file (`data/gold/state.db`, SQLite), so gold
  runs batch by batch in time order. Bronze and silver have no state and can run in any order.
- **A URL seen again** in a later batch is ignored: the first version wins.

**Any period can be replayed (backfill).** GDELT keeps all its files: the GKG since 2015, the
Article List since at least 2020. Changing the dates in the config rebuilds another period with the
same batches. Checked on two past days: same formats, and the GKG file is still the one stamped at
the end of the slot. Older periods get fewer names ([appendix](appendix.md#measurements-behind-the-design)).

**One function per slot.** Raw ingestion is a single function, `ingest_slot(T)`, where `T` is the
slot start in UTC. It downloads the files of the slot into `data/bronze/<T>/` and skips the files
already there, so running it twice is safe. Every file is checked against the md5 that the GDELT
mirror sends with it, written under a temporary name and renamed once complete; a `manifest.json`
marks a complete slot. Silver and gold follow as `data/silver/<T>.parquet` and
`data/gold/<T>.parquet`.

The offline replay calls `ingest_slot` for each slot of the window. The same function fits a DAG
scheduled every 15 minutes: each run handles the slot that just ended, and running the DAG over
past dates is the backfill. No scheduler in the MVP.

**A missing GKG file** never blocks the window: when it answers 404, the batch goes out without
names, and the run report counts it. A live run would first retry it for up to an hour.

## 4. What Storage receives

One Parquet file per batch: the new documents, keyed by `url_norm`, and the new size of the
stories that got copies.

| Field | From |
|---|---|
| `url`, `title`, `description`, `outlet_name` | Article List |
| `published_at` | the GKG precise publication time when present, else the Article List `date` |
| `published_at_source` | `gkg` (precise time in the GKG), `gdelt` (the Article List date) or `seen` (only the time GDELT saw the page, a few hours after publication); an Article List date inside the slot counts as `seen` |
| `names`, `persons`, `organizations`, `locations` | GKG |
| `first_seen_at` | the batch slot `T` |
| `cluster_id`, `cluster_size` | grouping of copies |
| `embedding` | title + description, model chosen in Retrieval |

A batch waits for its GKG file, so each document arrives complete, names included. A stored
document never changes; only its story's size grows.
