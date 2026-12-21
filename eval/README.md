# Search quality

`make eval` runs every query of `queries.jsonl` on `data/searchart.db`, takes the first 10
results, and scores them with `judgments.jsonl`, by query type.

## The queries

42 queries on real news of 12 to 21 December 2026, written from the news before looking at the
engine's results. For each one, `event` says what a relevant article is about, and `references`
lists 1 to 4 articles that a news search engine returned for it, with their URL.

| Type | What it tests | Example |
|---|---|---|
| keywords | a few words on one event | `french riots` |
| entity | a person, company or organization in the news | `howard lutnick` |
| question | a question in plain words | `who won the mls cup?` |
| paraphrase | an event told without its usual words | `japanese monetary tightening` |
| broad | a theme with several stories | `central bank interest rate decisions` |
| abstain | gibberish, or an event outside the dates: nothing should come back | `qwxz plorb` |

## The scores

- **p@5, p@10**: share of relevant results among the first 5 or 10. A missing result counts as not
  relevant, so an engine that returns 2 good results scores at most 0.40 at 5.
- **found@5**: share of queries with at least one relevant result in the first 5.
- **reference@10**: share of queries where one of the news engine's articles, or a copy of its
  story on another site, is in the first 10. Only the queries with such an article in the base count.
- **abstain**: share of these queries that got nothing back, and the mean number of results.
- **unjudged**: results with no judgment yet. They count as not relevant until judged.

## How results are judged

`make eval` writes the results without a judgment to `data/eval/unjudged.jsonl`. Each one is
judged relevant or not, from its title, description, source and date, against the query's `event`,
then added to `judgments.jsonl` with who judged it (`by`). Arthur's judgment wins over a model's.

- keywords, question, paraphrase: relevant if the article is about that event, or a direct
  development of it. The same kind of event elsewhere or at another time is not relevant.
- entity: relevant if the article is mainly about that person, company or organization. A passing
  mention, or someone else with the same name, is not.
- broad: relevant if the article is about the theme, whatever the event.
- abstain: relevant only if the article is about that event; nothing is relevant for gibberish.
- In every case: a page that is not an article (a tag page, a list of headlines, a live index) is
  not relevant.

1 606 results are judged, all by Claude Sonnet (`by: claude-sonnet`), blind to the variant that
found them, in batches pooled from every variant measured. They are not checked by a human yet:
judges disagree on borderline cases (a roundup that leads with another country, a preview written
before the event), and a judgment `by: arthur` overrides them.

## Results

`make eval` on the snapshot, with the engine as configured:

```
type             queries    p@5   p@10  found@5    reference@10  unjudged
keywords               9   0.98   0.89     1.00       0.00 of 5         0
entity                 8   0.90   0.93     1.00       0.00 of 5         0
question               8   1.00   0.99     1.00       0.00 of 3         0
paraphrase             8   0.65   0.69     1.00       0.33 of 3         0
broad                  6   0.93   0.90     1.00       0.00 of 4         0
abstain                3   nothing returned for 0.67 of them, 3.3 results on average
all but abstain       39   0.89   0.88     1.00      0.05 of 20         0
```

The variants measured to get there, on the same snapshot, every result judged:

| Variant | p@5 | p@10 | paraphrase p@5 |
|---|---|---|---|
| BM25 alone | 0.77 | 0.76 | 0.40 |
| Vectors alone | 0.83 | 0.81 | 0.58 |
| Both, merged by RRF, no reranker | 0.83 | 0.82 | 0.57 |
| + reranker on the first 50 of the fusion | 0.87 | 0.86 | 0.60 |
| **+ reranker on 10 of BM25 and 40 of the vectors (the engine)** | **0.89** | **0.88** | **0.65** |
| Reranker on 50 of the vectors only | 0.91 | 0.90 | 0.78 |

- **The reranker** is the largest gain. It is drawn to articles that only share words with the
  query, which is why BM25 brings 10 candidates of 50; on the vectors alone it scores higher, but
  the engine would no longer be hybrid, and BM25 is what catches unknown words.
- **Before that**, on the first base: dropping the listing pages took the entity queries from 0.78
  to 0.85, and requiring a cosine of 0.7 when no query word is known made gibberish return nothing.
- **The weights** (BM25 fields, freshness, story size, RRF k) moved precision at 5 by 0.03 at most;
  removing freshness cost 0.03. The V0 values stay.
- **A larger reranker**, `bge-reranker-base` (1 GB), reached 0.90 at 5 and 0.78 on paraphrases on 30
  candidates, at 650 ms a search instead of 140 ms.
- **reference@10 stays low** (1 query in 20): the articles a news search engine puts first come from
  BBC, Reuters or Al Jazeera, and ours are as relevant but from other outlets. The engine has no
  notion of outlet authority.
- **abstain:** the out-of-window query (`paris 2024 olympics opening ceremony`) still returns
  articles that mention Paris 2024; nothing in the text says they are about the past.
