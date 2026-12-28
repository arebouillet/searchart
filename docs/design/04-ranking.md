# 04 · Ranking

Ranking takes the candidates of both searches from Retrieval and returns the 5 results of
`/search` (or `limit` of them).

## Steps

1. **Relevance first: the reranker.** A cross-encoder reads the query together with the title and
   description of each of the 50 candidates (10 from BM25, 40 from the vectors) and scores how well
   the article answers it, from 0 to 1. The two searches compare a query and an article that were
   embedded or indexed apart; the cross-encoder sees both at once, so it tells *"Transnistria
   presidential election"* from an article on troops near Transnistria. Too slow for a million
   articles, fast enough for 50: about 140 ms on a laptop CPU. The model is
   `ms-marco-MiniLM-L-6` (22M parameters, 80 MB, trained on Bing query and passage pairs), run with
   onnxruntime at a pinned revision; it is not an LLM. Without the `[rerank]` section of
   `searchart.toml`, the relevance is the RRF score ([Retrieval](03-retrieval.md#2-merging-the-two-lists)).
2. **Two boosts: freshness weighs strongly, story size a little.**
   - **freshness:** this is a news engine, so among relevant articles the newest comes first. The
     bonus halves every 2 days: 1 for an article of the last hour, 0.5 two days earlier, 0.09 a week
     earlier. "Now" is the end of the snapshot (28 December, 14:00 UTC), not the real time: the data is frozen. A
     `seen` date (`published_at_source`) is only the time GDELT saw the page, so it gets half the
     bonus;
   - **story size:** the more copies the story has (`cluster_size`), the larger the bonus, on a log
     scale so that a story with 80 copies does not crush the rest.
3. **One article per story.** Copies of the same dispatch share a `cluster_id`: only the best-scored
   copy is kept.
4. **One article per site.** At most one result per domain in the top 5, so that one network of
   sites cannot fill it.
5. **Top 5.** Each result gives `title`, `url`, `source` (the outlet name, else the domain) and
   `published_at`. If fewer than 5 remain, fewer are returned.

**How the boosts combine.** `score = relevance × (1 + w_recency × freshness + w_size × ln(story size))`,
with `freshness` between 0 and 1. V0 weights: `w_recency` = 1, so the freshest article can double
its score, and `w_size` = 0.05, so a story of 600 copies gains a third. Measured on the
evaluation set before re-ranking: without freshness, 0.79 at 5; with the V0 weight, 0.82; with
twice that weight, 0.78, older relevant articles giving way to fresh off-topic ones.

**What the reranker brings**, measured on the snapshot of 12 to 21 December, on the 39
queries with an answer, at 5:

| Type of query | Without | With |
|---|---|---|
| keywords | 0.87 | 0.98 |
| entity | 0.85 | 0.90 |
| question | 0.97 | 1.00 |
| paraphrase | 0.57 | 0.65 |
| broad | 0.87 | 0.93 |
| all, at 5 / at 10 | 0.83 / 0.82 | **0.89 / 0.88** |

On that snapshot a search took about 250 ms instead of 110; on 1.5M articles, 300 instead of 100. A larger reranker, `bge-reranker-base` (1 GB), reaches
about 0.90 at 5 and 0.78 on paraphrases, for 650 ms a search.

**Which dates to trust.** 57 % of articles have a publication time from the GKG or GDELT. The other
43 % only have the time GDELT saw the page: about 2 hours late for a fresh article, wrong for an old
page seen again ([appendix](appendix.md#sourcing)).
