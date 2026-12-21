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
