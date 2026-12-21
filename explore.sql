-- DuckDB views over the data, to explore it from the repo root.
-- `make explore` builds data/explore.duckdb from this file; `make explore-data-ui` reruns it and opens the DuckDB web UI.

-- Pipeline layers, one Parquet file per 15-minute slot (after `make process`).
CREATE OR REPLACE VIEW silver AS SELECT * FROM 'data/silver/*.parquet';
CREATE OR REPLACE VIEW gold AS SELECT * FROM 'data/gold/*.parquet';
