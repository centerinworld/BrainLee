from fastapi import APIRouter, HTTPException
from fastapi.responses import FileResponse
from pathlib import Path

router = APIRouter()

def build_router(repository=None, asset_dir="data/news_assets"):
    if repository is None:
        repository = _LazyRepository()
    r=APIRouter()
    @r.get("/items")
    def items(limit: int=50, source_type: str | None = None, search: str | None = None, offset: int=0, category: str | None = None): return repository.list_items(limit, source_type=source_type, search=search, offset=offset, category=category)
    @r.get("/items/{item_id}")
    def item(item_id: int):
        value=repository.get_item(item_id)
        if value is None: raise HTTPException(404, "news item not found")
        return value
    @r.get("/sources")
    def sources(): return repository.list_sources()
    @r.get("/categories")
    def categories(): return repository.list_categories()
    @r.get("/coverage")
    def coverage(): return repository.coverage()
    @r.get("/asset/{sha256}")
    def asset(sha256: str):
        if len(sha256) != 64 or any(c not in "0123456789abcdef" for c in sha256): raise HTTPException(400, "invalid asset hash")
        path=Path(asset_dir)/sha256
        if not path.is_file(): raise HTTPException(404, "asset not found")
        return FileResponse(path)
    return r

def repository_from_connection(connection):
    from .repository import NewsRepository
    return NewsRepository(connection)

class _LazyRepository:
    def _repo(self):
        from db_compat import connect_primary_db
        return repository_from_connection(connect_primary_db(readonly=True))
    def list_items(self, limit, **kwargs): return self._repo().list_items(limit, **kwargs)
    def get_item(self, item_id): return self._repo().get_item(item_id)
    def list_sources(self): return self._repo().list_sources()
    def list_categories(self): return self._repo().list_categories()
    def coverage(self): return self._repo().coverage()
