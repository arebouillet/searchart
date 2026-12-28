[← README](../README.md) · [Setup](setup.md) · [Usage](usage.md) · [Sourcing](01-sourcing.md) · [Storage](02-storage.md) · [Retrieval](03-retrieval.md) · [Ranking](04-ranking.md) · **Evaluation** · [Appendix](appendix.md)

# 5. Evaluation

> Ask the engine questions whose answer we know, and count the good results.

Code: `src/searchart/evaluate.py`. Data: `eval/queries.jsonl` and `eval/judgments.jsonl`.

## How it works

```mermaid
flowchart LR
    N["real news"] -->|"written first"| Q["<b>queries.jsonl</b><br/>57 queries,<br/>6 types"]
    Q --> E["one version<br/>of the engine"]
    E --> R["first 10 results<br/>of each query"]
    R -->|"not judged yet"| J["<b>judge</b><br/>relevant or not?"]
    J --> G["<b>judgments.jsonl</b><br/>2,306 answers"]
    R --> M["<b>scores</b><br/>by type of query"]
    G --> M
    M -->|"change one thing,<br/>try again"| E
```

1. **Write the queries** from the news, not from what the engine returns.
2. **Run one version of the engine** and take its first 10 results. To know what a step brings, we compare versions that
   differ by one thing: without the vectors, without the cross-encoder, with another weight…
3. **Judge the new results,** without knowing which version found them. Each answer is kept for the
   next versions.
4. **Score by type of query:** an average hides a type that fails.
5. **Keep a change only if it gains more than the noise.** A rule of thumb here: under about 3 points, it may be
   chance.

`make eval` runs steps 2 and 4, with no API key: the judgments are in the repo. To try another setting:
`uv run searchart eval --set w_recency=2`. If it brings results nobody judged (column `unjudged`), they count as
wrong and are written to `data/eval/unjudged.jsonl`: judge them, add them to `judgments.jsonl`, then compare.

### The queries

| Type | What it tests | Example |
|---|---|---|
| keywords | a few words on one event | `french riots` |
| entity | a person, company or organization | `howard lutnick` |
| question | a question in plain words | `who won the mls cup?` |
| paraphrase | an event told without its usual words | `high street discount chain saved at the last minute from shutting down` |
| broad | a theme with several stories | `central bank interest rate decisions` |
| abstain | gibberish, or an event outside the dates: nothing should come back | `qwxz plorb` |

42 of them (**tuned**) were used to choose the settings. The 15 others (**held-out**) were written later and
committed before the engine ever ran on them; no setting changed after seeing their results. One tuned query
was not written blind: `french riots`, kept because the first version failed on it.

### The scores

From 0 (worst) to 1 (best). A missing or unjudged result counts as not relevant.

| Score | The question it answers |
|---|---|
| **p@5**, precision at 5 | Of the 5 results shown, how many are relevant? **The main score** |
| **p@10** | The same on the first 10: does quality drop further down? |
| **found@5** | Is there at least one good article in the first 5? |

## Results

`make eval` on the published snapshot, every result judged (the 4 abstain queries are apart):

| Queries | Count | p@5 | p@10 | found@5 |
|---|--:|--:|--:|--:|
| keywords | 12 | 0.88 | 0.83 | 1.00 |
| entity | 11 | 0.98 | 0.92 | 1.00 |
| question | 11 | 0.98 | 0.94 | 1.00 |
| paraphrase | 11 | 0.60 | 0.58 | 0.91 |
| broad | 8 | 0.90 | 0.88 | 1.00 |
| **all** | **53** | **0.87** | **0.83** | **0.98** |
| of which tuned | 39 | 0.87 | 0.85 | 1.00 |
| of which held-out | 14 | 0.86 | 0.76 | 0.93 |

- **At 5, the new queries score like the old ones** (0.86 against 0.87), and lower at 10 (0.76
  against 0.85). With 14 queries, this rules out a large overfitting of the settings, not a small one.
- **Paraphrases are the weak point.**
- The 4 **abstain** queries are apart: the 2 gibberish ones get nothing, as they should; the 2 about past
  events still return 10 articles each, on the same subject but not relevant.

### What each step brings

The engine was run with some of its steps removed, on the same database and the same 53 queries. The engine's row comes from `make eval`; the others were run once, with a script
that is not in the repo:

| Version of the engine | p@5 | p@10 | p@5 on paraphrases |
|---|--:|--:|--:|
| BM25 alone | 0.72 | 0.71 | 0.27 |
| Vectors alone | 0.75 | 0.75 | 0.42 |
| Both, merged by rank | 0.78 | 0.77 | 0.53 |
| Vectors alone, then the cross-encoder | 0.86 | 0.82 | 0.69 |
| ✅ **Both, then the cross-encoder (the engine)** | **0.87** | **0.83** | **0.60** |

Once the cross-encoder is there, the words and the meaning together score the same as the meaning alone: better
on entities (0.98 against 0.93), worse on paraphrases. These gaps are small for so few queries. The engine stays
hybrid: the word index brings the exact words, and tells gibberish.

## Choices

- **Judgments by an LLM, blind.** 2,306 results are too many to read by hand for a first version. Claude Sonnet
  judged them against the event of the query, from their title, description, source and date, without knowing which version found them. 6 were then
  corrected by Claude Opus: they were about a second landslide in Peru, not the one of the query.
- **Relevant or not, no grades.** Simple rules leave less room for disagreement:
  - keywords, question, paraphrase: the article is about that event, or a direct development of it. The same
    kind of event elsewhere or at another time does not count;
  - entity: the article is mainly about it, not a passing mention;
  - broad: the article is about the theme;
  - always: a page that is not an article does not count.
- **Judgments live in the repo,** so anyone can recompute the scores, and correct one: a judgment with
  `"by": "human"` wins over a model's.

## Limits

- **No human has checked the judgments yet.**
- **Few queries.** A gap of 3 points means nothing, and one held-out query weighs 7.
- **All outlets count the same:** a local site on the right event scores as high as Reuters.
- **A missed article is not counted.** The scores do not say whether a better or fresher one existed.

## What could be better

- **First, a small frozen database for regression tests,** the base for improving the engine further. CI only
  runs the unit tests and the type checks, because `make eval` needs the full 3.5 GB. A few thousand articles, published with the
  Release, would let CI run the real engine on every pull request and fail when a score drops. It would catch
  regressions, not replace `make eval`: finding an article among a few thousand is easier.
- **A freshness score:** the age of the relevant results in the first 5, against that of all the relevant
  articles already judged for the query. It needs no new judgment.
- **A human check** of a sample of the judgments, to measure how often the LLM is wrong.
