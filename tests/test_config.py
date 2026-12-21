from datetime import UTC, datetime
from pathlib import Path

from searchart.config import load_config


def test_load_config_reads_the_window_and_the_data_dir(tmp_path):
    path = tmp_path / "searchart.toml"
    path.write_text(
        "[window]\nstart = 2026-12-12T00:00:00Z\nend = 2026-12-19T00:00:00Z\n\n[paths]\ndata = \"data\"\n"
        "\n[embedding]\nmodel = \"minishlab/potion-retrieval-32M\"\nrevision = \"6fc8051\"\n"
    )

    cfg = load_config(path)

    assert cfg.start == datetime(2026, 12, 12, tzinfo=UTC)
    assert cfg.end == datetime(2026, 12, 19, tzinfo=UTC)
    assert cfg.data_dir == Path("data")
    assert cfg.model == "minishlab/potion-retrieval-32M"
    assert cfg.revision == "6fc8051"
