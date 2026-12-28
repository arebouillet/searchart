"""The search API: GET /search?q= returns the most relevant articles, 5 unless limit says otherwise."""

from fastapi import FastAPI, HTTPException, Query
from pydantic import BaseModel

from searchart.search import Engine


class Result(BaseModel):
    title: str
    url: str
    source: str  # the outlet's name, else the site's domain
    published_at: str  # ISO 8601, UTC


class SearchResponse(BaseModel):
    query: str
    results: list[Result]


def create_app(engine: Engine) -> FastAPI:
    app = FastAPI(title="searchart", description="News search over GDELT news, 12 to 21 December 2026.")

    @app.get("/search")
    def search(q: str = Query(description="free text"),
               limit: int = Query(5, ge=1, le=50, description="number of results")) -> SearchResponse:
        if not q.strip():
            raise HTTPException(status_code=422, detail="q is empty")
        return SearchResponse(query=q, results=[Result(**r) for r in engine.search(q, limit)])

    return app
