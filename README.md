# searchart

A news search engine over one week of English news from GDELT, 2026-12-12 to 2026-12-18 UTC.
`GET /search?q=` returns the 5 most relevant articles. The design is in [docs/design](docs/design/README.md).

## Setup

Requires [uv](https://docs.astral.sh/uv/) and Python 3.14.

```sh
make install   # dependencies
make test      # tests
make fetch     # download the week's GDELT files into data/bronze (about 3.3 GB, 4 min)
make process   # clean, join and group copies: data/silver, then data/gold
```

The week is set in `searchart.toml`; change it to rebuild another period.

## Data

News metadata from the [GDELT Project](https://www.gdeltproject.org/): the Article List and the
Global Knowledge Graph 2.1.
