from datetime import UTC, datetime, timedelta

from test_silver import URL, gal_line, gkg_row, write_bronze

from searchart.process import process_window

T = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)


def test_process_window_builds_silver_and_gold_and_reports_the_totals(tmp_path):
    write_bronze(tmp_path, [gal_line(URL, "Micron & Nvidia rally on chip demand - CNBC"),
                            gal_line("https://x.fr/a", "Titre", lang="fr")],
                 [gkg_row(URL, persons="jensen huang")])

    report = process_window(T, T + timedelta(minutes=15), tmp_path)

    assert (tmp_path / "silver" / "20261218120000.parquet").exists()
    assert (tmp_path / "gold" / "20261218120000.parquet").exists()
    assert report["slots"] == 1
    assert report["read"] == 2
    assert report["kept"] == 1
    assert report["dropped"] == {"not_english": 1}
    assert report["join_rate"] == 1.0
    assert report["documents"] == 1
    assert report["copies"] == 0


def test_process_window_skips_the_slots_already_processed(tmp_path):
    write_bronze(tmp_path, [gal_line(URL, "Micron & Nvidia rally on chip demand - CNBC")])
    process_window(T, T + timedelta(minutes=15), tmp_path)

    again = process_window(T, T + timedelta(minutes=15), tmp_path)

    assert again["skipped"] == 1
    assert again["documents"] == 0


def test_process_window_logs_the_plan_then_each_day(tmp_path, caplog):
    import logging

    write_bronze(tmp_path, [gal_line(URL, "Micron & Nvidia rally on chip demand - CNBC")])
    caplog.set_level(logging.INFO, logger="searchart")

    process_window(T, T + timedelta(minutes=15), tmp_path)

    assert "1 slots, 0 already processed, 1 to process" in caplog.text
    assert "2026-12-18: 1 slots, 1 articles kept" in caplog.text
