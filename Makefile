.PHONY: install test fetch process

install:  ## Install the dependencies
	uv sync

test:  ## Run the tests
	uv run pytest -q

fetch:  ## Download the week's GDELT files into data/bronze (about 4 GB)
	uv run searchart fetch

process:  ## bronze → silver → gold, slot by slot in time order
	uv run searchart process
