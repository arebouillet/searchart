# Search quality

How do we know that the engine finds the right articles, and that a change makes it better? We ask it
questions whose answer we know, and count the good results.

```mermaid
flowchart LR
    N["real news,<br/>12 to 28 December"] -->|"written once"| Q["<b>queries.jsonl</b><br/>57 queries, 6 types"]
    Q --> E["the engine,<br/>one variant"]
    E --> R["first 10 results<br/>of each query"]
    R -->|"never seen before"| J["<b>judge</b><br/>relevant or not?<br/>blind to the variant"]
    J --> G["<b>judgments.jsonl</b><br/>1 872 answers"]
    R --> M["<b>scores</b><br/>by type of query"]
    G --> M
    M -->|"keep the best,<br/>try another variant"| E
```

1. **Write the queries** from the news, not from what the engine returns.
2. **Run a variant** (BM25 alone, another weight, a reranker…) and take its first 10 results.
3. **Judge the results nobody has judged yet.** The judge sees the query and the article, not the
   variant. An answer is kept, so the next variant only needs its new results judged.
4. **Score by type of query,** because an average hides a type that fails.
5. **Keep a change only if the gain is larger than the noise,** about 0.03 on 39 queries.

`make eval` runs steps 2 and 4 on `data/searchart.db`, with no API key: the judgments are in the repo.
To try another setting: `uv run searchart eval --set w_recency=2`.

## The queries

57 queries on real news of 12 to 28 December 2026, written from the news before looking at the
engine's results. For each one, `event` says what a relevant article is about, and `references`
lists up to 4 articles that a news search engine returned for it, with their URL. One query is an
exception: `french riots` was kept because the V0 failed on it.

| Type | What it tests | Example |
|---|---|---|
| keywords | a few words on one event | `french riots` |
| entity | a person, company or organization in the news | `howard lutnick` |
| question | a question in plain words | `who won the mls cup?` |
| paraphrase | an event told without its usual words | `japanese monetary tightening` |
| broad | a theme with several stories | `central bank interest rate decisions` |
| abstain | gibberish, or an event outside the dates: nothing should come back | `qwxz plorb` |

They come in two groups (`split`):
- **tuned** (42): the queries used to choose the settings.
- **held-out** (15): written later, when 21 to 28 December were added, and committed before the
  engine ever ran on them. No setting was changed after seeing their results.

## The scores

Every score goes from 0 (worst) to 1 (best).

| Score | The question it answers | Example |
|---|---|---|
| **p@5** (precision at 5) | Of the 5 results shown, how many are relevant? This is the main score, since `/search` returns 5 articles | 4 good results out of 5: 0.80 |
| **p@10** | The same on the first 10, to see whether quality drops further down | 7 good results out of 10: 0.70 |
| **found@5** | Does the user find at least one good article in the first 5? | 11 queries out of 12: 0.92 |
| **reference@10** | Are the articles picked by a news search engine, or copies of their story, in our first 10? | `0.17 of 6`: 1 query out of the 6 whose reference is in our base |
| **unjudged** | How many results has nobody judged yet? They count as not relevant, so the scores are only final at 0 | 0 |

A missing result counts as not relevant: 2 good results and nothing else is 0.40 at 5, not 1.00.

The **abstain** queries have no good answer, so they are scored apart: how many got nothing back, which
is what we want, and how many results they got on average.

## How results are judged

`make eval` writes the results without a judgment to `data/eval/unjudged.jsonl`. Each one is
judged relevant or not, from its title, description, source and date, against the query's `event`,
then added to `judgments.jsonl` with who judged it (`by`). A human judgment wins over a model's.

- keywords, question, paraphrase: relevant if the article is about that event, or a direct
  development of it. The same kind of event elsewhere or at another time is not relevant.
- entity: relevant if the article is mainly about that person, company or organization. A passing
  mention, or someone else with the same name, is not.
- broad: relevant if the article is about the theme, whatever the event.
- abstain: relevant only if the article is about that event; nothing is relevant for gibberish.
- In every case: a page that is not an article (a tag page, a list of headlines, a live index) is
  not relevant.

1 872 results are judged, all by Claude Sonnet (`by: claude-sonnet`), blind to the variant that
found them, in batches pooled from every variant measured. They are not checked by a human yet:
judges disagree on borderline cases (a roundup that leads with another country, a preview written
before the event), and a judgment `by: human` overrides them.

## Results

`make eval` on the snapshot of 12 to 28 December, with the engine as configured:

| Queries | Count | Relevant in the first 5 (p@5) | Relevant in the first 10 (p@10) | At least one good in the first 5 (found@5) | Reference in the first 10 (reference@10) |
|---|---|---|---|---|---|
| keywords | 12 | 0.88 | 0.83 | 1.00 | 0.00 of 8 |
| entity | 11 | 0.98 | 0.92 | 1.00 | 0.00 of 6 |
| question | 11 | 0.98 | 0.94 | 1.00 | 0.00 of 6 |
| paraphrase | 11 | 0.62 | 0.60 | 0.91 | 0.17 of 6 |
| broad | 8 | 0.90 | 0.88 | 1.00 | 0.00 of 4 |
| **all of the above** | **53** | **0.87** | **0.83** | **0.98** | 0.03 of 30 |
| of which tuned | 39 | 0.88 | 0.85 | 1.00 | 0.05 of 20 |
| of which held-out | 14 | 0.86 | 0.76 | 0.93 | 0.00 of 10 |

Every result is judged. Of the 4 abstain queries, 2 got nothing back; the average is 5 results.

**The held-out queries score almost the same at 5 (0.86 against 0.88),** so the settings are not
fitted to the queries they were chosen on. Two misses are worth knowing:
- `chatbot maker halts in-house system that got online without permission` finds nothing, although
  the base has the story (*OpenAI Suspends Experimental Model After AI Agents Go Rogue*): the query
  shares no word with it, and the vectors do not see that they mean the same.
- `india coal mine blast` now puts another, more recent mine blast in India first: freshness wins
  over the event the query was written for.

The variants measured to get there, on the snapshot of 12 to 21 December, with the 39 tuned queries
that have an answer, every result judged:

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
- **reference@10 stays low** (1 query in 30): the articles a news search engine puts first come from
  BBC, Reuters or Al Jazeera, and ours are as relevant but from other outlets. The engine has no
  notion of outlet authority.
- **abstain:** gibberish gets nothing, but the two events outside the dates (Paris 2024, the 2022 World
  Cup final) still return articles that mention them; nothing in the text says they are about the past.

## Limits

- **No human check yet.** Every judgment comes from one LLM.
- **Small set.** On 39 queries, a gap of 0.03 means nothing; read 0.83 to 0.89 as a clear gain, not
  as two exact figures. The 14 held-out queries are fewer still: one of them weighs 0.07.
- **Relevance only.** The scores do not say whether a better or fresher article was missed.
