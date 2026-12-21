.PHONY: install test fetch process explore explore-data-ui

install:  ## Install the dependencies
	uv sync

test:  ## Run the tests
	uv run pytest -q

fetch:  ## Download the week's GDELT files into data/bronze (about 4 GB)
	uv run searchart fetch

process:  ## bronze → silver → gold, slot by slot in time order
	uv run searchart process

explore:  ## Build data/explore.duckdb, DuckDB views over the data (needs the duckdb CLI)
	duckdb data/explore.duckdb < explore.sql

explore-data-ui:  ## Refresh the views and open the DuckDB web interface on data/explore.duckdb
	duckdb -init explore.sql -ui data/explore.duckdb
