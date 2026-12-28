-- DuckDB views over the data, to explore it from the repo root.
-- `make explore` runs this file, then opens DuckDB's web interface on data/explore.duckdb.

-- Every view must find its files, or DuckDB stops: so no view on silver, which the snapshot does not
-- hold. After `make build-from-gdelt`, read it with SELECT * FROM 'data/silver/*.parquet'.

-- Gold, one Parquet file per 15-minute slot.
CREATE OR REPLACE VIEW gold AS SELECT * FROM 'data/gold/*.parquet';

-- The search database, one SQLite file. Every table but the full-text index
-- docs_fts, an SQLite FTS5 table that DuckDB cannot read: query it with sqlite3 (see docs/00-setup.md).
CREATE OR REPLACE VIEW docs AS
    SELECT * REPLACE (published_at::TIMESTAMPTZ AS published_at, first_seen_at::TIMESTAMPTZ AS first_seen_at)
    FROM sqlite_scan('data/searchart.db', 'docs');
CREATE OR REPLACE VIEW clusters AS SELECT * FROM sqlite_scan('data/searchart.db', 'clusters');
CREATE OR REPLACE VIEW vectors AS SELECT * FROM sqlite_scan('data/searchart.db', 'vectors');
CREATE OR REPLACE VIEW snapshot_meta AS SELECT * FROM sqlite_scan('data/searchart.db', 'snapshot_meta');
CREATE OR REPLACE VIEW batches AS SELECT * FROM sqlite_scan('data/searchart.db', 'batches');
