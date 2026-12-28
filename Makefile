.DEFAULT_GOAL := help
.PHONY: help build-from-snapshot build-from-gdelt serve eval explore test snapshot install

help:  ## Show the commands
	@echo "searchart: a news search engine over GDELT news, 12 to 28 December 2026. Commands:"
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  make %-20s %s\n", $$1, $$2}'

build-from-snapshot: install  ## Quick, to test the engine: download the snapshot already built (1.7 GB)
	rm -rf data/gold data/searchart.db
	uv run searchart download

build-from-gdelt: install  ## Slow, to see the pipeline run: rebuild from GDELT the dates in searchart.toml (7.4 GB)
	rm -rf data/silver data/gold data/searchart.db
	uv run searchart fetch
	uv run searchart process
	uv run searchart load

serve:  ## Start the search API on http://127.0.0.1:8000/search?q= (after a build)
	uv run searchart serve

eval:  ## Score the search on the 57 queries of eval/, by query type (after a build)
	uv run searchart eval

explore:  ## Open the data in DuckDB's web interface (needs the duckdb CLI)
	duckdb -init explore.sql -ui data/explore.duckdb

test:  ## Run the tests
	uv run pytest -q

snapshot:  ## Maintainers: compress searchart.db and gold into data/snapshot/ for a new GitHub Release
	uv run searchart snapshot

install:
	uv sync
