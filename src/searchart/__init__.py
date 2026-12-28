"""searchart: a news search engine built on GDELT news."""

import argparse
import json
import logging
import sqlite3
import sys
import time
from datetime import UTC, datetime
from pathlib import Path

from searchart.config import Config, load_config
from searchart.embed import load_embedder
from searchart.fetch import fetch_window, http_get
from searchart.load import load_window
from searchart.process import process_window
from searchart.snapshot import download_snapshot, github_open, github_token, make_snapshot


def main() -> None:
    parser = argparse.ArgumentParser(prog="searchart")
    parser.add_argument("--config", type=Path, default=Path("searchart.toml"))
    sub = parser.add_subparsers(dest="command", required=True)
    fetch = sub.add_parser("fetch", help="download the window's GDELT files into bronze")
    fetch.add_argument("--workers", type=int, default=8)
    sub.add_parser("process", help="bronze → silver → gold, slot by slot in time order")
    sub.add_parser("load", help="gold → searchart.db: documents, full-text index and embeddings")
    sub.add_parser("snapshot", help="compress searchart.db and gold into data/snapshot/ for a GitHub Release")
    sub.add_parser("download", help="download searchart.db and gold from the GitHub Release")
    serve = sub.add_parser("serve", help="start the search API: GET /search?q=")
    serve.add_argument("--host", default="127.0.0.1")
    serve.add_argument("--port", type=int, default=8000)
    search = sub.add_parser("search", help="print the results of a query")
    search.add_argument("query")
    search.add_argument("--limit", type=int, default=5, help="number of results (default 5)")
    evaluation = sub.add_parser("eval", help="score the search on eval/queries.jsonl, by query type")
    evaluation.add_argument("--set", action="append", default=[], metavar="NAME=VALUE",
                            help="change a [search] setting for this run, e.g. --set w_recency=0.5")
    args = parser.parse_args()

    _setup_logging()
    cfg = load_config(args.config)
    if args.command == "fetch":
        sys.exit(_fetch(cfg.start, cfg.end, cfg.data_dir, args.workers))
    if args.command == "process":
        _process(cfg.start, cfg.end, cfg.data_dir)
    if args.command == "load":
        _load(cfg)
    if args.command == "snapshot":
        _snapshot(cfg)
    if args.command == "download":
        _download(cfg)
    if args.command == "serve":
        _serve(cfg, args.host, args.port)
    if args.command == "search":
        _search(cfg, args.query, args.limit)
    if args.command == "eval":
        _eval(cfg, args.set)


class _StepFormatter(logging.Formatter):
    """Prefixes each line with its step: [download], [process], [dedup], [embed], [load], [snapshot],
    [search] or [eval]."""

    def format(self, record: logging.LogRecord) -> str:
        record.step = record.name.removeprefix("searchart.")
        return super().format(record)


def _setup_logging() -> None:
    handler = logging.StreamHandler()
    handler.setFormatter(_StepFormatter("%(asctime)s [%(step)s] %(message)s", datefmt="%H:%M:%S"))
    root = logging.getLogger("searchart")
    root.addHandler(handler)
    root.setLevel(logging.INFO)


def _fetch(start: datetime, end: datetime, data_dir: Path, workers: int) -> int:
    began = datetime.now(UTC)
    report = fetch_window(start, end, data_dir, get=http_get(workers), workers=workers)
    report["seconds"] = round((datetime.now(UTC) - began).total_seconds(), 1)
    path = _write_report(data_dir, "fetch", began, report)
    logging.getLogger("searchart.download").info(
        "%d/%d slots complete, %d Article List files, %d GKG files, %d slots without GKG, %d failed, "
        "%.1f s. Report: %s", report["complete"], report["slots"], report["gal_files"], report["gkg_files"],
        len(report["missing_gkg"]), len(report["failed"]), report["seconds"], path)
    return 1 if report["failed"] else 0


def _process(start: datetime, end: datetime, data_dir: Path) -> None:
    began = datetime.now(UTC)
    report = process_window(start, end, data_dir)
    report["seconds"] = round((datetime.now(UTC) - began).total_seconds(), 1)
    path = _write_report(data_dir, "process", began, report)
    log, dedup_log = logging.getLogger("searchart.process"), logging.getLogger("searchart.dedup")
    if report["skipped"] == report["slots"]:
        log.info("nothing to do: all %d slots already processed", report["slots"])
        return
    log.info("%d slots in %.1f s: %d lines read, %d English articles kept, join rate %.0f%%, dropped %s",
             report["slots"] - report["skipped"], report["seconds"], report["read"], report["kept"],
             100 * report["join_rate"], report["dropped"])
    dedup_log.info("%d documents, copy share %.0f%%, %d URLs seen again. Report: %s", report["documents"],
                   100 * report["copy_share"], report["seen_again"], path)


def _load(cfg: Config) -> None:
    began = datetime.now(UTC)
    report = load_window(cfg.start, cfg.end, cfg.data_dir, load_embedder(cfg.model, cfg.revision))
    report["seconds"] = round((datetime.now(UTC) - began).total_seconds(), 1)
    report["db_bytes"] = (cfg.data_dir / "searchart.db").stat().st_size
    path = _write_report(cfg.data_dir, "load", began, report)
    log = logging.getLogger("searchart.load")
    if report["missing"]:
        log.warning("%d slots have no gold file: run `searchart process` first", len(report["missing"]))
    if report["skipped"] == report["slots"]:
        log.info("nothing to do: all %d slots already loaded", report["slots"])
        return
    log.info("%d slots in %.1f s: %d documents loaded, searchart.db is %.2f GiB. Report: %s",
             report["slots"] - report["skipped"] - len(report["missing"]), report["seconds"], report["documents"],
             report["db_bytes"] / 2**30, path)


def _snapshot(cfg: Config) -> None:
    sizes = make_snapshot(cfg.data_dir)
    log = logging.getLogger("searchart.snapshot")
    for name, size in sizes.items():
        log.info("%s: %.0f MiB", name, size / 2**20)
    log.info("written to %s/. Publish them with: gh release create %s %s/snapshot/*", cfg.data_dir / "snapshot",
             cfg.tag, cfg.data_dir)


def _download(cfg: Config) -> None:
    log = logging.getLogger("searchart.snapshot")
    report = download_snapshot(cfg.repo, cfg.tag, cfg.data_dir, github_open(github_token()))
    if not report["downloaded"]:
        log.info("nothing to do: %s/searchart.db and %s/gold are already there", cfg.data_dir, cfg.data_dir)
    con = sqlite3.connect(f"file:{cfg.data_dir / 'searchart.db'}?mode=ro", uri=True)
    meta = dict(con.execute("SELECT key, value FROM snapshot_meta"))
    docs = con.execute("SELECT count(*) FROM docs").fetchone()[0]
    con.close()
    log.info("searchart.db: %d documents from %s to %s, embedded with %s", docs, meta["window_start"],
             meta["window_end"], meta["embedding_model"])


def _engine(cfg: Config, settings=None):
    from searchart.search import Engine

    db = cfg.data_dir / "searchart.db"
    if not db.exists():
        raise SystemExit(f"{db} not found: run `make build-from-snapshot` first")
    began = time.monotonic()
    reranker = None
    if cfg.rerank and ((settings or cfg.search).rerank_from_bm25 or (settings or cfg.search).rerank_from_vectors):
        from searchart.rerank import load_reranker

        reranker = load_reranker(*cfg.rerank)
    engine = Engine(db, load_embedder(cfg.model, cfg.revision), settings or cfg.search, reranker)
    logging.getLogger("searchart.search").info(
        "%d articles ready to search, %s, loaded in %.1f s", len(engine.ids),
        f"re-ranked by {reranker.model}" if reranker else "no re-ranking", time.monotonic() - began)
    return engine


def _serve(cfg: Config, host: str, port: int) -> None:
    import uvicorn

    from searchart.api import create_app

    app = create_app(_engine(cfg))
    logging.getLogger("searchart.search").info("try http://%s:%d/search?q=bank+of+japan, docs on /docs", host, port)
    uvicorn.run(app, host=host, port=port)


def _search(cfg: Config, query: str, limit: int) -> None:
    engine = _engine(cfg)
    began = time.monotonic()
    results = engine.search(query, limit)
    print(f"\n{len(results)} results for {query!r} in {1000 * (time.monotonic() - began):.0f} ms\n")
    for i, r in enumerate(results, start=1):
        print(f"{i}. {r['title']}\n   {r['source']}, {r['published_at']}\n   {r['url']}\n")


def _eval(cfg: Config, overrides: list[str]) -> None:
    import dataclasses

    from searchart.evaluate import LEGEND, evaluate, format_table, judgment_map, parse_overrides
    from searchart.silver import url_norm

    began = datetime.now(UTC)
    settings = parse_overrides(overrides, cfg.search)
    engine = _engine(cfg, settings)
    queries = [json.loads(line) for line in Path("eval/queries.jsonl").read_text().splitlines()]
    judged = Path("eval/judgments.jsonl")
    judgments = judgment_map(json.loads(line) for line in judged.read_text().splitlines()) if judged.exists() else {}

    def story_of(url_norm: str) -> str | None:
        row = engine.con.execute("SELECT cluster_id FROM docs WHERE url_norm = ?", (url_norm,)).fetchone()
        return row[0] if row else None

    report = evaluate(queries, engine.search, story_of, judgments)
    for item in report["unjudged"]:  # the judge reads the description too
        row = engine.con.execute("SELECT description FROM docs WHERE url_norm = ?", (url_norm(item["url"]),)).fetchone()
        item["description"] = row[0] if row else None
    todo = cfg.data_dir / "eval" / "unjudged.jsonl"
    todo.parent.mkdir(parents=True, exist_ok=True)
    todo.write_text("".join(json.dumps(item, ensure_ascii=False) + "\n" for item in report["unjudged"]))
    report["settings"] = dataclasses.asdict(settings)
    path = _write_report(cfg.data_dir, "eval", began, report)
    print(f"\n{format_table(report)}\n\n{LEGEND}\n")
    log = logging.getLogger("searchart.eval")
    if report["unjudged"]:
        log.info("%d results not judged yet, counted as not relevant: %s", len(report["unjudged"]), todo)
    log.info("report with every result: %s", path)


def _write_report(data_dir: Path, name: str, began: datetime, report: dict) -> Path:
    path = data_dir / "reports" / f"{name}-{began:%Y%m%dT%H%M%SZ}.json"
    path.parent.mkdir(parents=True, exist_ok=True)
    path.write_text(json.dumps(report, indent=2))
    return path
