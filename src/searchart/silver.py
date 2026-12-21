"""Silver: read one bronze slot, keep the English articles, clean them and join their GKG names.

Stateless: a slot's silver depends only on that slot's bronze files.
"""

import csv
import gzip
import html
import io
import json
import re
import sys
import zipfile
from collections import Counter
from collections.abc import Iterable
from datetime import UTC, datetime
from pathlib import Path
from urllib.parse import parse_qsl, urlencode, urlsplit

import polars as pl

from searchart.fetch import SLOT, stamp

csv.field_size_limit(sys.maxsize)  # some GKG fields are huge

TRACKING = re.compile(r"^(utm_.*|fbclid|gclid)$")
PRECISE = re.compile(r"<PAGE_PRECISEPUBTIMESTAMP>(\d{14})</PAGE_PRECISEPUBTIMESTAMP>")
UTC_TIME = pl.Datetime("us", "UTC")
SCHEMA = {
    "url_norm": pl.String,
    "url": pl.String,
    "domain": pl.String,
    "outlet_name": pl.String,
    "title": pl.String,
    "title_key": pl.String,
    "description": pl.String,
    "published_at": UTC_TIME,
    "published_at_source": pl.String,
    "names": pl.List(pl.String),
    "persons": pl.List(pl.String),
    "organizations": pl.List(pl.String),
    "locations": pl.List(pl.String),
    "first_seen_at": UTC_TIME,
}


def url_norm(url: str) -> str:
    """Host without www. and in lowercase, path without trailing /, query without tracking
    parameters. The scheme and the fragment are dropped."""
    parts = urlsplit(url.strip())
    host = parts.netloc.lower().removeprefix("www.")
    query = urlencode([(k, v) for k, v in parse_qsl(parts.query, keep_blank_values=True) if not TRACKING.match(k)])
    return host + parts.path.rstrip("/") + (f"?{query}" if query else "")


# A page whose URL has one of these folders, then a short name, lists articles: /tag/iran, /author/jane-doe.
LISTING_FOLDERS = {"tag", "tags", "topic", "topics", "category", "categories", "author", "authors", "people",
                   "search", "archive", "archives", "section", "sections", "hub", "keyword", "keywords", "subject",
                   "subjects"}
LISTING_TITLE = re.compile(r"^(tag|topic|category|author)\s*[:|]|\barchives?(\s*[-|–].*)?$|search results"
                           r"|^find all the latest news|^[^|]* news \| latest news$", re.IGNORECASE)


def is_listing_page(url_norm: str, title: str) -> bool:
    """A tag, topic, author, archive or search page, or a homepage: a list of articles, not an article."""
    path, _, query = url_norm[len(url_norm.split("/")[0].split("?")[0]):].partition("?")
    folders = [f for f in path.lower().split("/") if f]
    if not folders:
        return not query or query.startswith("paged=")
    last = folders[-1].split(".")[0]
    if LISTING_FOLDERS & set(folders) and not last.isdigit() and len(re.split(r"[-_]+", last)) <= 4:
        return True
    return bool(LISTING_TITLE.search(title))


def title_key(title: str, outlet_name: str) -> str:
    """The title used to find copies: no « - Outlet » suffix, lowercase, no punctuation."""
    for sep in (" - ", " | ", " — "):
        suffix = f"{sep}{outlet_name}".lower()
        if outlet_name and title.lower().endswith(suffix):
            title = title[: -len(suffix)]
            break
    return " ".join(re.sub(r"\W+", " ", title.lower()).split())


def silver_slot(t: datetime, data_dir: Path) -> dict:
    """Write data_dir/silver/<t>.parquet from the slot's bronze files; return the slot's counts."""
    slot_dir = Path(data_dir) / "bronze" / stamp(t)
    manifest = json.loads((slot_dir / "manifest.json").read_text())
    gkg = _read_gkg(slot_dir / "gkg" / manifest["gkg_file"]) if manifest["gkg_file"] else {}

    rows, seen, dropped, read = [], set(), Counter(), 0
    for line in _gal_lines(slot_dir / "gal" / name for name in manifest["gal_files"]):
        read += 1
        try:
            article = json.loads(line)
        except json.JSONDecodeError:
            dropped["malformed"] += 1
            continue
        if not article.get("url"):
            dropped["malformed"] += 1
        elif article.get("lang") != "en":
            dropped["not_english"] += 1
        elif not (title := html.unescape(article.get("title") or "").strip()):
            dropped["empty_title"] += 1
        elif is_listing_page(key := url_norm(article["url"]), title):
            dropped["not_an_article"] += 1
        elif key in seen:
            dropped["duplicate_url"] += 1
        else:
            seen.add(key)
            rows.append(_row(article, key, title, gkg.get(key), t))

    out = Path(data_dir) / "silver" / f"{stamp(t)}.parquet"
    out.parent.mkdir(parents=True, exist_ok=True)
    tmp = out.with_name(out.name + ".tmp")
    pl.DataFrame(rows, schema=SCHEMA).write_parquet(tmp)
    tmp.replace(out)
    joined = sum(1 for r in rows if r["names"] or r["persons"] or r["organizations"])
    return {"slot": stamp(t), "read": read, "kept": len(rows), "joined": joined, "dropped": dict(dropped)}


def _row(article: dict, key: str, title: str, names: dict | None, t: datetime) -> dict:
    names = names or {}
    outlet = article.get("outletName") or ""
    published_at, source = _published_at(names.get("precise"), _iso(article.get("date")), t)
    return {
        "url_norm": key,
        "url": article["url"],
        "domain": article.get("domain") or "",
        "outlet_name": outlet,
        "title": title,
        "title_key": title_key(title, outlet),
        "description": html.unescape(article.get("desc") or "").strip(),
        "published_at": published_at,
        "published_at_source": source,
        "names": names.get("names", []),
        "persons": names.get("persons", []),
        "organizations": names.get("organizations", []),
        "locations": names.get("locations", []),
        "first_seen_at": t,
    }


def _published_at(precise: datetime | None, gdelt_date: datetime | None, t: datetime) -> tuple[datetime, str]:
    """The publication time and where it comes from: "gkg" (precise time in the GKG), "gdelt"
    (the Article List date, when it falls outside the slot) or "seen" (only the time GDELT saw
    the page: an upper bound of the publication time)."""
    if precise:
        return precise, "gkg"
    if gdelt_date and not t <= gdelt_date < t + SLOT:
        return gdelt_date, "gdelt"
    return gdelt_date or t, "seen"


def _gal_lines(paths: Iterable[Path]) -> Iterable[str]:
    for path in paths:
        with gzip.open(path, "rt", encoding="utf-8", errors="replace") as f:
            yield from (line for line in f if line.strip())


def _read_gkg(path: Path) -> dict[str, dict]:
    """GKG rows by url_norm: names without their character offsets, without duplicates."""
    out = {}
    with zipfile.ZipFile(path) as z, z.open(z.namelist()[0]) as f:
        text = io.TextIOWrapper(f, encoding="utf-8", errors="replace")
        for cols in csv.reader(text, delimiter="\t", quoting=csv.QUOTE_NONE):
            if len(cols) < 27:
                continue
            precise = PRECISE.search(cols[26])
            out[url_norm(cols[4])] = {
                "names": _unique(n.rsplit(",", 1)[0] for n in cols[23].split(";")),
                "persons": _unique(cols[11].split(";")),
                "organizations": _unique(cols[13].split(";")),
                "locations": _unique(loc.split("#")[1] for loc in cols[9].split(";") if "#" in loc),
                "precise": datetime.strptime(precise.group(1), "%Y%m%d%H%M%S").replace(tzinfo=UTC)
                if precise
                else None,
            }
    return out


def _unique(items: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(i.strip() for i in items if i.strip()))


def _iso(value: str | None) -> datetime | None:
    try:
        return datetime.fromisoformat(value) if value else None
    except ValueError:
        return None
