import pytest

from searchart.evaluate import LEGEND, evaluate, format_table, judgment_map, parse_overrides
from searchart.search import Settings


def query(qid, text, qtype="keywords", references=()):
    return {"id": qid, "query": text, "type": qtype, "event": f"about {text}",
            "references": [{"url": url} for url in references]}


def result(url, title="A title"):
    return {"title": title, "url": url, "source": "Outlet", "published_at": "2026-12-18T07:45:00Z"}


def search_returning(results_by_query):
    return lambda q, limit: results_by_query.get(q, [])[:limit]


def no_story(url):
    return None


def test_precision_counts_the_relevant_results_in_the_top_k_and_an_unjudged_one_as_not_relevant():
    queries = [query("q1", "floods")]
    search = search_returning({"floods": [result(f"https://site{i}.com/a") for i in range(10)]})
    judgments = judgment_map([{"query_id": "q1", "url": "https://site0.com/a", "relevant": True, "by": "claude"},
                              {"query_id": "q1", "url": "https://site1.com/a", "relevant": True, "by": "claude"},
                              {"query_id": "q1", "url": "https://site2.com/a", "relevant": False, "by": "claude"},
                              {"query_id": "q1", "url": "https://site7.com/a", "relevant": True, "by": "claude"}])

    scores = evaluate(queries, search, no_story, judgments)["by_type"]["keywords"]

    assert scores["p@5"] == pytest.approx(2 / 5)
    assert scores["p@10"] == pytest.approx(3 / 10)
    assert scores["found@5"] == 1.0
    assert scores["unjudged"] == 6


def test_a_query_with_fewer_results_than_k_is_not_rewarded():
    queries = [query("q1", "floods")]
    search = search_returning({"floods": [result("https://site0.com/a")]})
    judgments = judgment_map([{"query_id": "q1", "url": "https://site0.com/a", "relevant": True, "by": "claude"}])

    assert evaluate(queries, search, no_story, judgments)["by_type"]["keywords"]["p@5"] == pytest.approx(1 / 5)


def test_a_human_judgment_wins_over_a_model_s_whatever_the_order():
    rows = [{"query_id": "q1", "url": "https://www.site.com/a/", "relevant": False, "by": "human"},
            {"query_id": "q1", "url": "https://site.com/a", "relevant": True, "by": "claude"}]

    assert judgment_map(rows) == {("q1", "site.com/a"): False}


def test_a_reference_counts_as_found_when_a_result_is_the_same_story_on_another_site():
    queries = [query("q1", "floods", references=["https://reuters.com/floods", "https://not-in-db.com/x"])]
    search = search_returning({"floods": [result("https://site0.com/a"), result("https://msn.com/copy")]})
    stories = {"reuters.com/floods": "story-1", "msn.com/copy": "story-1", "site0.com/a": "story-0"}

    report = evaluate(queries, search, stories.get, {})

    assert report["by_type"]["keywords"]["reference@10"] == 1.0
    assert report["queries"][0]["references_in_db"] == 1


def test_a_query_whose_references_are_all_missing_from_the_base_is_left_out_of_reference_at_10():
    queries = [query("q1", "floods", references=["https://not-in-db.com/x"]), query("q2", "fires")]
    search = search_returning({"floods": [result("https://site0.com/a")]})

    assert evaluate(queries, search, no_story, {})["by_type"]["keywords"]["reference@10"] is None


def test_an_abstain_query_scores_well_when_nothing_comes_back():
    queries = [query("q1", "qwxz plorb", "abstain"), query("q2", "paris 2024 olympics", "abstain")]
    search = search_returning({"paris 2024 olympics": [result("https://site0.com/a"), result("https://site1.com/a")]})

    scores = evaluate(queries, search, no_story, {})["by_type"]["abstain"]

    assert scores["empty"] == 0.5
    assert scores["results"] == 1.0


def test_the_unjudged_results_come_with_what_a_judge_needs_and_abstain_ones_are_listed_too():
    queries = [query("q1", "floods"), query("q2", "qwxz plorb", "abstain")]
    search = search_returning({"floods": [result("https://site0.com/a", "Floods hit Valencia")],
                               "qwxz plorb": [result("https://site1.com/a")]})

    unjudged = evaluate(queries, search, no_story, {})["unjudged"]

    assert unjudged[0] == {"query_id": "q1", "query": "floods", "type": "keywords", "event": "about floods",
                           "url": "https://site0.com/a", "title": "Floods hit Valencia", "source": "Outlet",
                           "published_at": "2026-12-18T07:45:00Z"}
    assert [u["query_id"] for u in unjudged] == ["q1", "q2"]


def test_search_settings_can_be_overridden_by_name_with_their_type():
    settings = parse_overrides(["w_recency=0.5", "candidates=100"], Settings())

    assert settings.w_recency == 0.5
    assert settings.candidates == 100
    assert isinstance(settings.candidates, int)
    with pytest.raises(SystemExit, match="unknown setting"):
        parse_overrides(["w_freshness=1"], Settings())


def test_the_table_has_one_line_per_query_type_and_one_for_all_but_abstain():
    from searchart.evaluate import format_table

    queries = [query("q1", "floods"), query("q2", "jensen huang", "entity"), query("q3", "qwxz", "abstain")]
    search = search_returning({"floods": [result("https://site0.com/a")]})
    judgments = judgment_map([{"query_id": "q1", "url": "https://site0.com/a", "relevant": True, "by": "claude"}])

    lines = format_table(evaluate(queries, search, no_story, judgments)).splitlines()

    assert [line.split()[0] for line in lines[1:]] == ["keywords", "entity", "abstain", "all"]
    assert "0.20" in lines[1]


def test_the_queries_never_used_for_tuning_are_also_scored_apart():
    queries = [query("q1", "floods") | {"split": "tuned"}, query("q2", "storm") | {"split": "held-out"},
               query("q3", "qwxz", "abstain") | {"split": "held-out"}]
    search = search_returning({"floods": [result("https://site0.com/a")], "storm": [result("https://site1.com/a")]})
    judgments = judgment_map([{"query_id": "q1", "url": "https://site0.com/a", "relevant": True, "by": "claude"},
                              {"query_id": "q2", "url": "https://site1.com/a", "relevant": False, "by": "claude"}])

    report = evaluate(queries, search, no_story, judgments)

    assert report["by_split"]["tuned"]["p@5"] == pytest.approx(1 / 5)
    assert report["by_split"]["held-out"] | {"p@5": 0.0, "queries": 1} == report["by_split"]["held-out"]
    assert [line.split()[0] for line in format_table(report).splitlines()][-2:] == ["tuned", "held-out"]


def test_the_legend_explains_every_column_of_the_table():
    report = evaluate([query("q1", "floods")], search_returning({}), no_story, {})
    columns = format_table(report).splitlines()[0].split()[2:]

    assert [line.split()[0] for line in LEGEND.splitlines() if line[0] != " "] == columns
