.DEFAULT_GOAL := help
.PHONY: help build-from-snapshot build-from-gdelt explore test snapshot install

help:  ## Show the commands
	@echo "searchart: a news search engine over one week of GDELT. Commands:"
	@grep -E '^[a-z-]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  make %-20s %s\n", $$1, $$2}'

build-from-snapshot: install  ## Quick, to test the engine: download the week already built (0.9 GB, 1 min)
	rm -rf data/gold data/searchart.db
	uv run searchart download

build-from-gdelt: install  ## Slow, to see the pipeline run: rebuild from GDELT the dates in searchart.toml (3.3 GB, 8 min a week)
	rm -rf data/silver data/gold data/searchart.db
	uv run searchart fetch
	uv run searchart process
	uv run searchart load

explore:  ## Open the data in DuckDB's web interface (needs the duckdb CLI)
	duckdb -init explore.sql -ui data/explore.duckdb

test:  ## Run the tests
	uv run pytest -q

snapshot:  ## Maintainers: compress searchart.db and gold into data/snapshot/ for a new GitHub Release
	uv run searchart snapshot

install:
	uv sync
