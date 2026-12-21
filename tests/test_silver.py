import gzip
import io
import json
import zipfile
from datetime import UTC, datetime

import polars as pl

from searchart.silver import is_listing_page, silver_slot, title_key, url_norm

T = datetime(2026, 12, 18, 12, 0, tzinfo=UTC)
SLOT = "20261218120000"


def test_url_norm_keeps_host_path_and_useful_query_only():
    assert url_norm("https://www.Example.com/a/b/?utm_source=x&id=3&fbclid=y#top") == "example.com/a/b?id=3"
    assert url_norm("http://example.com/a/") == "example.com/a"


def test_title_key_drops_the_outlet_suffix_case_and_punctuation():
    assert title_key("Micron beats estimates - CNBC", "CNBC") == "micron beats estimates"
    assert title_key("Fed holds rates | Reuters", "Reuters") == "fed holds rates"
    assert title_key("War - and peace!", "CNBC") == "war and peace"


def gal_line(url, title, lang="en", desc="A description.", date="2026-12-18T11:14:04.000Z", outlet="CNBC"):
    return json.dumps({"url": url, "domain": url.split("/")[2], "outletName": outlet, "title": title,
                       "desc": desc, "lang": lang, "date": date, "author": ""})


def gkg_row(url, persons="", orgs="", locations="", all_names="", extras=""):
    cols = [""] * 27
    cols[4], cols[11], cols[13], cols[9], cols[23], cols[26] = url, persons, orgs, locations, all_names, extras
    return "\t".join(cols)


def write_bronze(data_dir, gal_lines, gkg_rows=None):
    slot_dir = data_dir / "bronze" / SLOT
    (slot_dir / "gal").mkdir(parents=True)
    with gzip.open(slot_dir / "gal" / "20261218120100.gal.json.gz", "wt") as f:
        f.write("\n".join(gal_lines) + "\n")
    gkg_file = None
    if gkg_rows is not None:
        (slot_dir / "gkg").mkdir()
        gkg_file = "20261218121500.gkg.csv.zip"
        buf = io.BytesIO()
        with zipfile.ZipFile(buf, "w") as z:
            z.writestr("20261218121500.gkg.csv", "\n".join(gkg_rows) + "\n")
        (slot_dir / "gkg" / gkg_file).write_bytes(buf.getvalue())
    manifest = {"slot": SLOT, "gal_files": ["20261218120100.gal.json.gz"], "gkg_file": gkg_file}
    (slot_dir / "manifest.json").write_text(json.dumps(manifest))


URL = "https://www.cnbc.com/2026/12/18/micron.html"


def test_silver_slot_keeps_english_articles_joined_with_their_gkg_names(tmp_path):
    write_bronze(
        tmp_path,
        [
            gal_line(URL, "Micron &amp; Nvidia rally - CNBC", desc="Shares &quot;rise&quot;."),
            gal_line("https://lemonde.fr/x", "Un titre", lang="fr"),
            "{not json",
            gal_line(URL + "?utm_source=rss", "Micron & Nvidia rally - CNBC"),
        ],
        [
            gkg_row(URL, persons="jensen huang;howard lutnick;jensen huang", orgs="nvidia;intel",
                    locations="1#China#CH#CH#35#105#CH;1#Iran#IR#IR#32#53#IR",
                    all_names="Jensen Huang,120;Howard Lutnick,434;Jensen Huang,900",
                    extras="<PAGE_PRECISEPUBTIMESTAMP>20261218110000</PAGE_PRECISEPUBTIMESTAMP>"),
            gkg_row("https://only-in-gkg.com/a"),
        ],
    )

    stats = silver_slot(T, tmp_path)

    rows = pl.read_parquet(tmp_path / "silver" / f"{SLOT}.parquet").to_dicts()
    assert len(rows) == 1
    row = rows[0]
    assert row["url_norm"] == "cnbc.com/2026/12/18/micron.html"
    assert row["url"] == URL
    assert row["title"] == "Micron & Nvidia rally - CNBC"
    assert row["title_key"] == "micron nvidia rally"
    assert row["description"] == 'Shares "rise".'
    assert row["outlet_name"] == "CNBC"
    assert row["names"] == ["Jensen Huang", "Howard Lutnick"]
    assert row["persons"] == ["jensen huang", "howard lutnick"]
    assert row["organizations"] == ["nvidia", "intel"]
    assert row["locations"] == ["China", "Iran"]
    assert row["published_at"] == datetime(2026, 12, 18, 11, 0, tzinfo=UTC)
    assert row["first_seen_at"] == T
    assert stats == {"slot": SLOT, "read": 4, "kept": 1, "joined": 1,
                     "dropped": {"not_english": 1, "malformed": 1, "duplicate_url": 1}}


def test_silver_slot_without_gkg_file_keeps_articles_without_names(tmp_path):
    write_bronze(tmp_path, [gal_line(URL, "Micron rally")])

    stats = silver_slot(T, tmp_path)

    row = pl.read_parquet(tmp_path / "silver" / f"{SLOT}.parquet").to_dicts()[0]
    assert row["names"] == []
    assert row["published_at"] == datetime(2026, 12, 18, 11, 14, 4, tzinfo=UTC)
    assert stats["joined"] == 0


def test_silver_slot_records_where_the_publication_date_comes_from(tmp_path):
    precise = "<PAGE_PRECISEPUBTIMESTAMP>20261218110000</PAGE_PRECISEPUBTIMESTAMP>"
    write_bronze(
        tmp_path,
        [
            gal_line("https://a.com/gkg", "Dated by the GKG"),
            gal_line("https://b.com/gdelt", "Dated by GDELT", date="2026-12-18T09:30:00.000Z"),
            gal_line("https://c.com/seen", "Only the crawl time", date="2026-12-18T12:01:00.000Z"),
            gal_line("https://d.com/none", "No date at all", date=None),
        ],
        [gkg_row("https://a.com/gkg", extras=precise)],
    )
    silver_slot(T, tmp_path)

    rows = {r["url_norm"]: r for r in pl.read_parquet(tmp_path / "silver" / f"{SLOT}.parquet").to_dicts()}
    assert rows["a.com/gkg"]["published_at_source"] == "gkg"
    assert rows["a.com/gkg"]["published_at"] == datetime(2026, 12, 18, 11, 0, tzinfo=UTC)
    assert rows["b.com/gdelt"]["published_at_source"] == "gdelt"
    assert rows["b.com/gdelt"]["published_at"] == datetime(2026, 12, 18, 9, 30, tzinfo=UTC)
    assert rows["c.com/seen"]["published_at_source"] == "seen"
    assert rows["d.com/none"]["published_at_source"] == "seen"
    assert rows["d.com/none"]["published_at"] == T


def test_silver_slot_drops_the_pages_that_are_not_articles(tmp_path):
    write_bronze(tmp_path, [
        gal_line(URL, "Micron rallies"),
        gal_line("https://www.nbcchicago.com/tag/ohare-airport/", "Tag: O'Hare Airport – NBC Chicago"),
        gal_line("https://driving.ca/author/stephaniewallcraft", "Stephanie Wallcraft | Driving"),
        gal_line("https://newstalk1290.com/", "NewsTalk 1290 – News and Talk of Texoma"),
        gal_line("https://funds-europe.com/clearstream-content", "Clearstream Archives"),
    ])

    stats = silver_slot(T, tmp_path)

    assert stats["kept"] == 1
    assert stats["dropped"] == {"not_an_article": 4}


def test_a_listing_page_is_told_from_its_url_or_its_title_but_an_article_under_such_a_path_is_kept():
    assert is_listing_page("smh.com.au/topic/christmas-hp4", "Topic | Christmas | The Sydney Morning Herald")
    assert is_listing_page("chescotimes.com?paged=925", "Page 925")
    assert is_listing_page("dailysabah.com/tags/iran", "Iran | Search Results | Daily Sabah")
    assert is_listing_page("newsnow.co.uk/h/World+News/Asia", "Malaysian Politics News | Latest News")
    assert not is_listing_page("taipeitimes.com/News/taiwan/archives/2026/12/16/2003869555", "Torpedo tube report")
    assert not is_listing_page("lestimes.com?p=92231", "Reclaiming professionalism in the public service")
    assert not is_listing_page("legallyindia.com/convos/topic/504847-who-would-be-the-top-10-nlsiu-alumni", "Top 10")
    assert not is_listing_page("hurriyetdailynews.com/turkiye-aims-to-climb", "Türkiye aims to climb - Latest News")
