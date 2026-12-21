.DEFAULT_GOAL := help
.PHONY: help setup explore test build snapshot install

help:  ## Show the commands
	@echo "searchart: a news search engine over one week of GDELT. Commands:"
	@grep -E '^[a-z]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  make %-9s %s\n", $$1, $$2}'

setup: install  ## Start here: install, then download the week already built (searchart.db and gold, 0.8 GB)
	uv run searchart download

explore:  ## Open the data in DuckDB's web interface (needs the duckdb CLI)
	duckdb -init explore.sql -ui data/explore.duckdb

test:  ## Run the tests
	uv run pytest -q

build: install  ## Rebuild the data from GDELT instead of downloading it: 3.3 GB and 8 min a week
	uv run searchart fetch
	uv run searchart process
	uv run searchart load

snapshot:  ## Maintainers: compress searchart.db and gold into data/snapshot/ for a GitHub Release
	uv run searchart snapshot

install:
	uv sync
