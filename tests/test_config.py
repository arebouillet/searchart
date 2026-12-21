from datetime import UTC, datetime
from pathlib import Path

from searchart.config import load_config


def test_load_config_reads_the_window_and_the_data_dir(tmp_path):
    path = tmp_path / "searchart.toml"
    path.write_text(
        "[window]\nstart = 2026-12-12T00:00:00Z\nend = 2026-12-19T00:00:00Z\n\n[paths]\ndata = \"data\"\n"
        "\n[embedding]\nmodel = \"minishlab/potion-retrieval-32M\"\nrevision = \"6fc8051\"\n"
        "\n[snapshot]\nrepo = \"arebouillet/searchart\"\ntag = \"snapshot-2026-12-12\"\n"
    )

    cfg = load_config(path)

    assert cfg.start == datetime(2026, 12, 12, tzinfo=UTC)
    assert cfg.end == datetime(2026, 12, 19, tzinfo=UTC)
    assert cfg.data_dir == Path("data")
    assert cfg.model == "minishlab/potion-retrieval-32M"
    assert cfg.revision == "6fc8051"
    assert (cfg.repo, cfg.tag) == ("arebouillet/searchart", "snapshot-2026-12-12")


def test_the_search_settings_come_from_the_search_section_with_defaults_for_the_rest(tmp_path):
    from searchart.search import Settings

    path = tmp_path / "searchart.toml"
    path.write_text(
        "[window]\nstart = 2026-12-12T00:00:00Z\nend = 2026-12-19T00:00:00Z\n\n[paths]\ndata = \"data\"\n"
        "\n[embedding]\nmodel = \"m\"\nrevision = \"r\"\n\n[snapshot]\nrepo = \"o/r\"\ntag = \"t\"\n"
        "\n[search]\ntitle_weight = 2.0\nhalf_life_hours = 24\n"
    )

    cfg = load_config(path)

    assert cfg.search == Settings(title_weight=2.0, half_life_hours=24)


def test_the_reranker_comes_from_the_rerank_section_and_is_off_without_it(tmp_path):
    base = ("[window]\nstart = 2026-12-12T00:00:00Z\nend = 2026-12-19T00:00:00Z\n\n[paths]\ndata = \"data\"\n"
            "\n[embedding]\nmodel = \"m\"\nrevision = \"r\"\n\n[snapshot]\nrepo = \"o/r\"\ntag = \"t\"\n")
    path = tmp_path / "searchart.toml"
    path.write_text(base)
    assert load_config(path).rerank is None

    path.write_text(base + "\n[rerank]\nmodel = \"Xenova/ms-marco-MiniLM-L-6-v2\"\nrevision = \"a091\"\n")
    assert load_config(path).rerank == ("Xenova/ms-marco-MiniLM-L-6-v2", "a091")
