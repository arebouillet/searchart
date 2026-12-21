-- DuckDB views over the data, to explore it from the repo root.
-- `make explore` runs this file, then opens DuckDB's web interface on data/explore.duckdb.

-- Pipeline layers, one Parquet file per 15-minute slot (after `make build`).
CREATE OR REPLACE VIEW silver AS SELECT * FROM 'data/silver/*.parquet';
CREATE OR REPLACE VIEW gold AS SELECT * FROM 'data/gold/*.parquet';
