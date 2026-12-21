.DEFAULT_GOAL := help
.PHONY: help install test build explore

help:  ## Show the commands
	@echo "searchart: a news search engine over one week of GDELT. Commands:"
	@grep -E '^[a-z]+:.*## ' $(MAKEFILE_LIST) | awk 'BEGIN {FS = ":.*## "} {printf "  make %-8s %s\n", $$1, $$2}'

install:  ## Install the dependencies (needs uv)
	uv sync

test:  ## Run the tests
	uv run pytest -q

build:  ## Rebuild the data from GDELT: download the week (3.3 GB), silver, gold, then searchart.db
	uv run searchart fetch
	uv run searchart process
	uv run searchart load

explore:  ## Open the data in DuckDB's web interface (needs the duckdb CLI)
	duckdb -init explore.sql -ui data/explore.duckdb
