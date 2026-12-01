from app.config import settings
from app.types import SearchBackend


def get_backend() -> SearchBackend:
    """Pick the search backend from SEARCH_BACKEND (stub | bm25 | onyx)."""
    name = settings.SEARCH_BACKEND
    if name == "stub":
        from app.search.stub import StubSearch
        return StubSearch()
    if name == "bm25":
        try:
            from app.search.local_bm25 import LocalBM25Search
        except ImportError as e:
            raise NotImplementedError(
                "SEARCH_BACKEND=bm25 but app/search/local_bm25.py is not merged yet "
                "(Workstream D). Use SEARCH_BACKEND=stub for now.") from e
        return LocalBM25Search()
    if name == "onyx":
        try:
            from app.search.onyx import OnyxSearch
        except ImportError as e:
            raise NotImplementedError(
                "SEARCH_BACKEND=onyx but app/search/onyx.py is not merged yet "
                "(Workstream A). Use SEARCH_BACKEND=stub for now.") from e
        return OnyxSearch()
    raise ValueError(f"Unknown SEARCH_BACKEND={name!r}; expected stub | bm25 | onyx")
