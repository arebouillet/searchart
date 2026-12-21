from datetime import UTC, datetime, timedelta

import numpy as np
import pytest
from fastapi.testclient import TestClient

from searchart.api import create_app
from searchart.load import load_window
from searchart.search import Engine, Settings, freshness, fts_query
from test_load import T0, FakeModel, gold_row, write_gold

NOW = datetime(2026, 12, 19, tzinfo=UTC)
A, B, C = [1.0, 0.0, 0.0, 0.0], [0.0, 1.0, 0.0, 0.0], [0.0, 0.0, 1.0, 0.0]


def engine(tmp_path, rows, vectors=None, settings=Settings()):
    """A searchart.db holding rows, all in the slot T0, and an engine on it."""
    model = FakeModel(vectors or {})
    write_gold(tmp_path, T0, rows)
    load_window(T0, T0 + timedelta(minutes=15), tmp_path, model.embedder)
    return Engine(tmp_path / "searchart.db", model.embedder, settings)


def urls(results):
    return [r["url"] for r in results]


def test_the_query_words_are_joined_with_or_without_stopwords_or_fts_syntax():
    assert fts_query("How is the Bank of Japan raising rates?") == '"bank" OR "japan" OR "raising" OR "rates"'
    assert fts_query('c++ AND "nvidia" OR NOT*') == '"c" OR "nvidia"'
    assert fts_query("the of and") == ""


def test_freshness_halves_every_two_days_and_counts_half_for_a_seen_date():
    s = Settings()
    assert freshness(NOW - timedelta(hours=48), "gkg", NOW, s) == pytest.approx(0.5)
    assert freshness(NOW - timedelta(hours=48), "seen", NOW, s) == pytest.approx(0.25)
    assert freshness(NOW + timedelta(hours=1), "gdelt", NOW, s) == pytest.approx(1.0)
    assert freshness(NOW - timedelta(days=7), "gkg", NOW, s) == pytest.approx(0.5 ** 3.5)


def test_an_article_with_only_some_of_the_words_is_found(tmp_path):
    e = engine(tmp_path, [gold_row("cnbc.com/a", "Bank of Japan tightening ahead")], {"Bank": A})

    results = e.search("japanese monetary tightening")

    assert urls(results) == ["https://www.cnbc.com/a"]


def test_the_vector_search_finds_an_article_that_shares_no_word_with_the_query(tmp_path):
    e = engine(tmp_path, [gold_row("cnbc.com/a", "Bank raises its key rate"),
                          gold_row("bbc.co.uk/b", "Floods hit Valencia")],
               {"monetary": A, "Bank": A, "Floods": B})

    results = e.search("monetary policy")

    assert urls(results) == ["https://www.cnbc.com/a"]


def test_an_article_far_from_the_query_is_not_returned(tmp_path):
    e = engine(tmp_path, [gold_row("bbc.co.uk/b", "Floods hit Valencia")], {"Floods": B, "zebra": C})

    assert e.search("zebra crossings") == []


def test_only_the_best_copy_of_a_story_is_kept(tmp_path):
    e = engine(tmp_path, [
        gold_row("cnbc.com/a", "Floods hit Valencia", published_at=T0 - timedelta(days=2)),
        gold_row("msn.com/b", "Floods hit Valencia", cluster_id="cnbc.com/a", cluster_size=2),
    ], {"Floods": B, "floods": B})

    results = e.search("floods valencia")

    assert urls(results) == ["https://www.msn.com/b"]


def test_only_one_article_per_site_is_kept(tmp_path):
    e = engine(tmp_path, [gold_row("cnbc.com/a", "Floods hit Valencia"),
                          gold_row("cnbc.com/b", "Floods hit Valencia again")], {"Floods": B, "floods": B})

    assert len(e.search("floods valencia")) == 1


def test_among_equally_relevant_articles_the_freshest_comes_first(tmp_path):
    e = engine(tmp_path, [
        gold_row("cnbc.com/old", "Floods hit Valencia", published_at=T0 - timedelta(days=5)),
        gold_row("bbc.co.uk/new", "Floods hit Valencia", published_at=T0),
    ], {"Floods": B, "floods": B})

    assert urls(e.search("floods valencia")) == ["https://www.bbc.co.uk/new", "https://www.cnbc.com/old"]


def test_a_result_gives_the_title_the_url_the_source_and_the_date(tmp_path):
    e = engine(tmp_path, [gold_row("cnbc.com/a", "Floods hit Valencia", outlet_name="CNBC"),
                          gold_row("bbc.co.uk/b", "Floods in Valencia", outlet_name="")], {"Floods": B, "floods": B})

    results = {r["url"]: r for r in e.search("floods valencia")}

    assert results["https://www.cnbc.com/a"] == {"title": "Floods hit Valencia", "url": "https://www.cnbc.com/a",
                                                 "source": "CNBC", "published_at": "2026-12-12T00:00:00Z"}
    assert results["https://www.bbc.co.uk/b"]["source"] == "bbc.co.uk"


def test_at_most_five_results(tmp_path):
    rows = [gold_row(f"site{i}.com/a", f"Floods hit Valencia, report {i}") for i in range(8)]
    e = engine(tmp_path, rows, {"Floods": B, "floods": B})

    assert len(e.search("floods valencia")) == 5


def test_the_engine_refuses_a_snapshot_built_with_another_model(tmp_path):
    engine(tmp_path, [gold_row("cnbc.com/a", "Floods hit Valencia")])

    with pytest.raises(SystemExit, match="fake-model"):
        Engine(tmp_path / "searchart.db", FakeModel(model="other-model").embedder, Settings())


def test_the_api_answers_a_search_and_rejects_an_empty_query(tmp_path):
    client = TestClient(create_app(engine(tmp_path, [gold_row("cnbc.com/a", "Floods hit Valencia")],
                                          {"Floods": B, "floods": B})))

    ok = client.get("/search", params={"q": "floods valencia"})
    assert ok.status_code == 200
    assert ok.json()["query"] == "floods valencia"
    assert [r["url"] for r in ok.json()["results"]] == ["https://www.cnbc.com/a"]
    assert client.get("/search", params={"q": "   "}).status_code == 422
    assert client.get("/search").status_code == 422


def test_the_number_of_results_can_be_raised_or_lowered(tmp_path):
    rows = [gold_row(f"site{i}.com/a", f"Floods hit Valencia, report {i}") for i in range(8)]
    e = engine(tmp_path, rows, {"Floods": B, "floods": B})

    assert len(e.search("floods valencia", limit=7)) == 7
    assert len(e.search("floods valencia", limit=2)) == 2


def test_the_api_takes_a_limit_from_1_to_50(tmp_path):
    rows = [gold_row(f"site{i}.com/a", f"Floods hit Valencia, report {i}") for i in range(8)]
    client = TestClient(create_app(engine(tmp_path, rows, {"Floods": B, "floods": B})))

    assert len(client.get("/search", params={"q": "floods valencia"}).json()["results"]) == 5
    assert len(client.get("/search", params={"q": "floods valencia", "limit": 7}).json()["results"]) == 7
    assert client.get("/search", params={"q": "floods valencia", "limit": 0}).status_code == 422
    assert client.get("/search", params={"q": "floods valencia", "limit": 51}).status_code == 422


class FakeReranker:
    """Scores each text with the logit given for a phrase it contains, 0 otherwise; records its calls."""

    def __init__(self, logits):
        self.logits, self.calls = logits, []

    def score(self, query, texts):
        self.calls.append((query, list(texts)))
        return np.array([next((v for k, v in self.logits.items() if k in t), 0.0) for t in texts])


def test_when_no_query_word_is_in_the_index_the_vectors_alone_need_a_high_similarity(tmp_path):
    rows = [gold_row("bbc.co.uk/b", "Floods hit Valencia")]
    e = engine(tmp_path, rows, {"Floods": B, "zorvex": [0.8, 0.6, 0.0, 0.0], "floods": [0.8, 0.6, 0.0, 0.0]})

    assert e.search("zorvex blintap") == []
    assert urls(e.search("floods blintap")) == ["https://www.bbc.co.uk/b"]


def test_the_reranker_reorders_the_candidates_by_reading_the_title_and_the_description(tmp_path):
    rows = [gold_row("cnbc.com/a", "Floods hit Valencia", description="Rain everywhere."),
            gold_row("bbc.co.uk/b", "Floods: what we know")]
    reranker = FakeReranker({"hit Valencia": -5.0, "what we know": 5.0})
    e = engine(tmp_path, rows, {"Floods": B, "floods": B})
    e.reranker = reranker

    assert urls(e.search("floods valencia")) == ["https://www.bbc.co.uk/b", "https://www.cnbc.com/a"]
    assert sorted(reranker.calls[0][1]) == ["Floods hit Valencia. Rain everywhere.", "Floods: what we know"]


def test_only_the_first_candidates_of_each_search_are_reranked_and_returned(tmp_path):
    rows = [gold_row(f"site{i}.com/a", f"Floods hit Valencia, report {i}") for i in range(8)]
    reranker = FakeReranker({})
    e = engine(tmp_path, rows, {"Floods": B, "floods": B},
               settings=Settings(rerank_from_bm25=3, rerank_from_vectors=0))
    e.reranker = reranker

    assert len(e.search("floods valencia")) == 3
    assert len(reranker.calls[0][1]) == 3


def test_the_reranker_reads_the_candidates_of_both_searches(tmp_path):
    rows = [gold_row("cnbc.com/a", "Floods hit Valencia"), gold_row("bbc.co.uk/b", "Storm damage in Spain")]
    reranker = FakeReranker({})
    e = engine(tmp_path, rows, {"Floods": [0.0, 0.8, 0.6, 0.0], "floods": B, "Storm": B},
               settings=Settings(rerank_from_bm25=1, rerank_from_vectors=1))
    e.reranker = reranker

    e.search("floods valencia")

    assert sorted(reranker.calls[0][1]) == ["Floods hit Valencia", "Storm damage in Spain"]
