# 04 · Ranking

Ranking takes the merged candidates from Retrieval and returns the 5 results of `/search`.

## Steps

1. **Relevance first.** Each candidate starts from its RRF score ([Retrieval](03-retrieval.md)).
2. **Two boosts: freshness weighs strongly, story size a little.**
   - **freshness:** this is a news engine, so among relevant articles the newest comes first. The
     newer the article within the week, the larger the bonus; an article published before the week
     gets none. A `seen` date (`published_at_source`) is only the time GDELT saw the page: how far
     to trust it is set on the evaluation set;
   - **story size:** the more copies the story has (`cluster_size`), the larger the bonus, on a log
     scale so that a story with 80 copies does not crush the rest.
3. **One article per story.** Copies of the same dispatch share a `cluster_id`: only the best-scored
   copy is kept.
4. **One article per site.** At most one result per domain in the top 5, so that one network of
   sites cannot fill it.
5. **Top 5.** Each result gives `title`, `url`, `source` (the outlet name, else the domain) and
   `published_at`. If fewer than 5 remain, fewer are returned.

**How the boosts combine.** `score = RRF × (1 + w_recency × recency + w_size × log(cluster_size))`,
with `recency` between 0 and 1 over the week. The two weights are set on the evaluation set:
`w_recency` is the larger one, as long as it does not bring off-topic articles into the top 5.

**Which dates to trust.** 57 % of articles have a publication time from the GKG or GDELT. The other
43 % only have the time GDELT saw the page: about 2 hours late for a fresh article, wrong for an old
page seen again ([appendix](appendix.md#sourcing)).
