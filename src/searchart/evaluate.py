"""Search quality: run the eval queries, score the results with the relevance judgments, by query type."""

import dataclasses
from collections.abc import Callable, Iterable

from searchart.search import Settings
from searchart.silver import url_norm

TYPES = ["keywords", "entity", "question", "paraphrase", "broad", "abstain"]
SPLITS = ["tuned", "held-out"]  # the queries used to choose the settings, and those written after

LEGEND = """\
p@5            share of relevant results in the first 5, from 0 to 1: the main score
p@10           the same in the first 10
found@5        share of queries with at least one relevant result in the first 5
reference@10   share of queries where an article picked by a news search engine is in the first 10,
               of the queries whose article is in the base
unjudged       results nobody judged yet, counted as not relevant"""


def judgment_map(rows: Iterable[dict]) -> dict[tuple[str, str], bool]:
    """(query id, normalized URL) → relevant. A human judgment wins over a model's, whatever the order."""
    judged: dict[tuple[str, str], tuple[bool, bool]] = {}
    for row in rows:
        key, by_human = (row["query_id"], url_norm(row["url"])), row.get("by") == "human"
        if by_human or not judged.get(key, (False, False))[1]:
            judged[key] = (bool(row["relevant"]), by_human)
    return {key: relevant for key, (relevant, _) in judged.items()}


def evaluate(queries: list[dict], search: Callable[[str, int], list[dict]], story_of: Callable[[str], str | None],
             judgments: dict[tuple[str, str], bool], k: int = 10) -> dict:
    """Search every query, mark each of the top k results relevant, not relevant or unjudged, then score.

    p@5, p@10: relevant results among the first 5 or 10, an unjudged or missing result counting as not relevant.
    found@5: share of queries with at least one relevant result in the first 5.
    reference@10: share of queries where an article picked by a news search engine, or a copy of its story,
    is in the first 10; only queries with at least one such article in the base count.
    by_split scores the queries used for tuning and those never used apart, abstain left out.
    abstain queries should get nothing back: empty is the share that did, results the mean number returned.
    """
    per_query, unjudged = [], []
    for q in queries:
        results = search(q["query"], k)
        marks = [judgments.get((q["id"], url_norm(r["url"]))) for r in results]
        references = {story_of(url_norm(ref["url"])) for ref in q.get("references", [])} - {None}
        per_query.append({
            "id": q["id"], "type": q["type"], "split": q.get("split"), "query": q["query"],
            "references_in_db": len(references),
            "reference_found": bool(references & {story_of(url_norm(r["url"])) for r in results}),
            "results": [dict(r, relevant=mark) for r, mark in zip(results, marks)],
        })
        unjudged += [{"query_id": q["id"], "query": q["query"], "type": q["type"], "event": q["event"], **r}
                     for r, mark in zip(results, marks) if mark is None]
    answerable = [q for q in per_query if q["type"] != "abstain"]
    return {"by_type": {t: _scores([q for q in per_query if q["type"] == t], t)
                        for t in TYPES if any(q["type"] == t for q in per_query)}
            | {"all but abstain": _scores(answerable, "all")},
            "by_split": {s: _scores([q for q in answerable if q["split"] == s], "all")
                         for s in SPLITS if any(q["split"] == s for q in answerable)},
            "queries": per_query, "unjudged": unjudged}


def _scores(queries: list[dict], qtype: str) -> dict:
    n = len(queries)
    if qtype == "abstain":
        return {"queries": n, "empty": _mean([not q["results"] for q in queries]),
                "results": _mean([len(q["results"]) for q in queries])}
    with_reference = [q for q in queries if q["references_in_db"]]
    return {
        "queries": n,
        "p@5": _mean([_relevant(q, 5) / 5 for q in queries]),
        "p@10": _mean([_relevant(q, 10) / 10 for q in queries]),
        "found@5": _mean([_relevant(q, 5) > 0 for q in queries]),
        "reference@10": _mean([q["reference_found"] for q in with_reference]) if with_reference else None,
        "with_reference": len(with_reference),
        "unjudged": sum(r["relevant"] is None for q in queries for r in q["results"]),
    }


def _relevant(q: dict, k: int) -> int:
    return sum(bool(r["relevant"]) for r in q["results"][:k])


def _mean(values: list) -> float:
    return sum(values) / len(values) if values else 0.0


def parse_overrides(pairs: list[str], settings: Settings) -> Settings:
    """["w_recency=0.5", ...] → settings with those values, each cast to the type of its field."""
    types = {f.name: f.type for f in dataclasses.fields(settings)}
    changes = {}
    for pair in pairs:
        name, _, value = pair.partition("=")
        if name not in types:
            raise SystemExit(f"unknown setting {name!r}: one of {', '.join(types)}")
        changes[name] = int(value) if types[name] in (int, "int") else float(value)
    return dataclasses.replace(settings, **changes)


def format_table(report: dict) -> str:
    """One line per query type, abstain last, then all the types but abstain together, then by split."""
    lines = [f"{'type':<16}{'queries':>8}{'p@5':>7}{'p@10':>7}{'found@5':>9}{'reference@10':>16}{'unjudged':>10}"]
    for name, s in (report["by_type"] | report["by_split"]).items():
        if name == "abstain":
            continue
        if name == "all but abstain" and (abstain := report["by_type"].get("abstain")):
            lines.append(f"{'abstain':<16}{abstain['queries']:>8}   nothing returned for {abstain['empty']:.2f} "
                         f"of them, {abstain['results']:.1f} results on average")
        reference = "-" if s["reference@10"] is None else f"{s['reference@10']:.2f} of {s['with_reference']}"
        lines.append(f"{name:<16}{s['queries']:>8}{s['p@5']:>7.2f}{s['p@10']:>7.2f}{s['found@5']:>9.2f}"
                     f"{reference:>16}{s['unjudged']:>10}")
    return "\n".join(lines)
