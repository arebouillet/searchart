# Appendix

Details for readers who want to dig further. Each block page stays short and links here.

## Sourcing

### Comparison of the two datasets

Measured on 2026-12-18, 30 searches, top 5 per search, so 150 results per variant. 428 distinct
articles judged by Claude Haiku and Claude Sonnet, blind to the source. They disagree or are unsure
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

### GDELT traps

- **The CDN caches 404s for an hour.** On `data.gdeltproject.org`, a request made just before a
  file is published caches the 404, and the file stays invisible for an hour. Read from
  `storage.googleapis.com/data.gdeltproject.org` instead.
- **The Article List has no manifest.** Its files are found by trying each minute of the slot; a
  404 means no file that minute.
- **The `date` field mixes two meanings:** the publication time when GDELT found one, else the
  time GDELT saw the article. The GKG has a precise publication time for 55 % of articles.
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
