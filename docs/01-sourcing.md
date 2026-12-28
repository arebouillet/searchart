[← README](../README.md) · [Setup](setup.md) · [Usage](usage.md) · **Sourcing** · [Storage](02-storage.md) · [Retrieval](03-retrieval.md) · [Ranking](04-ranking.md) · [Evaluation](05-evaluation.md) · [Appendix](appendix.md)

# 1. Sourcing

> Turn the raw files of GDELT into clean English articles, with the copies of a same story grouped.

Code: `fetch.py`, `silver.py`, `gold.py`, `process.py`, in `src/searchart/`.

## The source: GDELT, two files per slot

[GDELT](https://www.gdeltproject.org/) lists the world's news every 15 minutes, in two separate files
that share the article URL:

| | Article List | GKG (Global Knowledge Graph) |
|---|---|---|
| Gives | title, short description, date, outlet | people, organizations and places named in the full text, precise publication time |
| Every 15 minutes | 1 to 3 small files, within the slot | 1 file, stamped at the end of the slot |
| Join key | `url` | `DocumentIdentifier`: the same URL, once both are normalized |

**Why both.** A CNBC article of 18 December:

| From the Article List | From the GKG |
|---|---|
| *Micron earnings test tech-fueled stock market rally* | Jensen Huang, Howard Lutnick, Nvidia, Intel, Broadcom… |

The title only talks about Micron. A search for *Jensen Huang* finds this article through the GKG
names alone.

## How it works

```mermaid
flowchart LR
    A["Article List"] --> B
    K["GKG"] --> B[("<b>bronze</b><br/>files as<br/>downloaded")]
    B -->|"keep English, clean,<br/>join on the URL"| S[("<b>silver</b><br/>one row<br/>per article")]
    S -->|"drop URLs already seen,<br/>group copies"| G[("<b>gold</b><br/>articles<br/>and stories")]
    G --> D["Storage"]
```

| Layer | What it holds | Why it exists | 12 to 28 December |
|---|---|---|---|
| **bronze** | the GDELT files as downloaded, one folder per slot | rebuild everything after a code change, without downloading again | 6.5M Article List lines, 7.4 GB |
| **silver** | one row per English article and slot: clean title and URL, with its GKG names | one clean schema out of two raw formats | 1,766,239 rows |
| **gold** | each URL once, with the story it belongs to | the final data, ready for any search engine | 1,515,078 articles, 941,426 stories |

Everything moves by **slot**, 15 minutes of news:

1. **Fetch.** `ingest_slot(T)` downloads the files of one slot, checks their md5, and marks the slot
   complete. Running it twice is safe.
2. **Clean (silver).** Keep English, drop the pages that only list articles (tag, author, archive
   pages: 4 % of the lines), decode titles, normalize URLs into `url_norm`, join the two files on it.
   82 % of the final articles get their names; the others keep title and description.
3. **Group copies (gold).** One dispatch is republished by many sites. An article is a copy
   when its cleaned title is that of an earlier one, first seen less than 72 hours before. Titles under 25
   characters (*Live updates*) are never grouped. Copies share a `cluster_id`; none is deleted. 44 % of the articles have at least one copy.

### The gold schema

One Parquet file per slot, in `data/gold/`.

| Column | Content |
|---|---|
| `url_norm` | the key: the URL without scheme, `www.` or tracking parameters |
| `url`, `domain`, `outlet_name` | the URL as published, its site, the outlet's name |
| `title`, `description` | as published, HTML entities decoded |
| `title_key` | the title used to find copies: no outlet suffix, lowercase, no punctuation |
| `published_at` | the best publication time available |
| `published_at_source` | where it comes from: `gkg` (precise time, 48 % of articles), `gdelt` (Article List date, when it differs from the slot, 16 %) or `seen` (only the time GDELT saw the page, 36 %) |
| `names`, `persons`, `organizations`, `locations` | from the GKG, empty without a GKG row |
| `first_seen_at` | the slot in which GDELT listed the article |
| `cluster_id`, `cluster_size` | the story (the `url_norm` of its first copy) and its size so far |

## Choices

- **GDELT rather than CC-NEWS** (Common Crawl's news pages, with their full text). Both were tested on
  the same day with the same 30 searches:

  | | ✅ **GDELT** | CC-NEWS |
  |---|--:|--:|
  | English articles per day | **137,000** | 66,000 |
  | Download for one week, estimated from that day | **≈ 4 GB** | ≈ 85 GB |
  | Good results in the top 5 of a keyword search | **73–78 %** | 68–73 % |

  With less text per article, GDELT finds at least as many good articles, for a download 20 times
  smaller. [How it was measured](appendix.md#comparison-of-the-two-datasets).
- **No crawling of the article pages.** Title, description and names are enough for a good search,
  and a quarter of the pages we sampled could not be fetched.
- **Raw files are kept.** A cleaning rule can change: replaying it costs minutes, not a download.
- **One function per slot and per step** (`ingest_slot`, `silver_slot`, `gold_slot`). The build calls them in
  a loop; a scheduler could call them every 15 minutes.
- **Any period can be replayed.** GDELT keeps its files, so a backfill is the same build on other dates
  ([checked](appendix.md#backfill-check) on two past days).
- **Copies are grouped, not deleted.** The number of copies tells how big a story is, and
  [Ranking](04-ranking.md) uses it.
- **The 72 hours run on the time GDELT saw the article,** not on its publication time: it is always
  there and always moves forward, so gold can run slot by slot.
- **The first version of a URL wins.** GDELT visits some pages every day, each time with a new date;
  the earliest one is the closest to the publication.
- **A missing GKG file never blocks.** The slot goes out without names, and the run report counts it.

## What could be better

- **Live ingestion:** run the steps from a DAG every 15 minutes, waiting up to an hour for a late GKG file
  before closing the slot.
- **Same story, other headline:** only identical cleaned titles are grouped today. Compare near-identical
  titles too, confirmed by shared GKG names.
- **Networks of sites:** the hundreds of local sites of one radio network each count as a copy, which
  inflates the size of its stories. Count by parent site instead.
- **Repeated descriptions:** empty the ones a site puts on many of its pages.
- **Code version:** store a hash of the cleaning code with the data, and rebuild silver and gold when
  it changes.

File formats, cleaning rules, GDELT traps and measurements: [appendix](appendix.md#sourcing).
