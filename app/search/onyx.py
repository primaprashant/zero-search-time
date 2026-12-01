"""OnyxSearch: SearchBackend over Onyx v5.1.4 `POST /api/search` (plan §0, §2.1, §3 A5).

Request/response models: .onyx/backend/onyx/server/features/search/models.py (v5.1.4)
  SearchRequest  {query, sources?, document_sets?, tags?[{tag_key, tag_value}], time_cutoff?,
                  persona_id?, provider?, model?, skip_query_expansion, message_history?}
  SearchResponse {results: [{citation_id, title, content, link, source_type, updated_at}]}

Onyx's tag filter is one OpenSearch `terms` clause (all tags OR-ed, across keys), so a request
carries either `scope` tags or `scope_type` tags, never both. Onyx's filter is an optimisation;
the index.json check below is the guarantee (same company AND access the role can see).
"""
import re
from pathlib import Path

import httpx

from app.config import settings
from app.types import ROLE_CAN_SEE, Company, DocMeta, Role, SearchHit, Source, scope_tag

try:
    from app.corpus import allowed, doc_id_from_link, load_index
except ImportError:  # TODO: switch to app.corpus when D merges
    import json

    _INDEX = Path(__file__).resolve().parents[2] / "corpus" / "index.json"
    _LINK = re.compile(r"https://corpus\.local/(.+)$")

    def load_index() -> dict[str, DocMeta]:
        data = json.loads(_INDEX.read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {m["doc_id"]: m for m in data}

    def allowed(meta: DocMeta, company: Company, role: Role) -> bool:
        return meta["company"] == company and meta["access"] in ROLE_CAN_SEE[role]

    def doc_id_from_link(link: str | None) -> str | None:
        m = _LINK.match(link or "")
        return m.group(1) if m else None


SNIPPET_MAX = 600
SEARCH = "/search"
SEARCH_RAW = "/search/raw"          # not in v5.1.4 (main only: no LLM); probed once, then cached
# v5.1.4 wraps chunks of file-connector docs (zip fallback) in this guidance text; strip it.
_FILE_EXCERPT = re.compile(r"^Only a short excerpt from this document is shown below\..*?\n\nExcerpt: ", re.S)


def build_tags(company: Company, role: Role, source: Source | None = None) -> list[dict[str, str]]:
    if source:
        return [{"tag_key": "scope_type", "tag_value": scope_tag(company, a, source)}
                for a in sorted(ROLE_CAN_SEE[role])]
    return [{"tag_key": "scope", "tag_value": scope_tag(company, a)} for a in sorted(ROLE_CAN_SEE[role])]


class OnyxSearch:
    name = "onyx"
    _path: str | None = None        # resolved search path, shared by all instances (probe once)

    def __init__(self, client: httpx.Client | None = None, index: dict[str, DocMeta] | None = None):
        self._client = client or httpx.Client(
            base_url=settings.ONYX_API_URL.rstrip("/"),
            headers={"Authorization": f"Bearer {settings.ONYX_API_TOKEN}"},
            timeout=httpx.Timeout(90.0, connect=5.0),   # /search runs LLM section selection
        )
        self._index = index
        if settings.ONYX_SEARCH_PATH in (SEARCH, SEARCH_RAW):
            type(self)._path = settings.ONYX_SEARCH_PATH

    def _post(self, body: dict) -> list[dict]:
        cls = type(self)
        if cls._path is None:
            r = self._client.post(SEARCH_RAW, json=body)
            if r.status_code in (404, 405):
                cls._path = SEARCH
            else:
                r.raise_for_status()
                cls._path = SEARCH_RAW
                return r.json().get("results", [])
        r = self._client.post(cls._path, json=body)
        r.raise_for_status()
        return r.json().get("results", [])

    def search(self, query: str, company: Company, role: Role,
               source: Source | None = None, k: int = 8) -> list[SearchHit]:
        query = query.strip()[:2048]
        if not query or k <= 0:
            return []
        body = {"query": query, "tags": build_tags(company, role, source), "skip_query_expansion": True}
        results = self._post(body)
        index = self._index if self._index is not None else load_index()

        hits: list[SearchHit] = []
        seen: set[str] = set()
        for res in results:                                   # Onyx order = rank; first wins
            doc_id = doc_id_from_link(res.get("link"))
            meta = index.get(doc_id) if doc_id else None
            if meta is None or doc_id in seen or not allowed(meta, company, role):
                continue
            if source and meta["source"] != source:
                continue
            seen.add(doc_id)
            snippet = _FILE_EXCERPT.sub("", res.get("content") or "", count=1).strip()
            hits.append({
                "doc_id": doc_id, "company": meta["company"], "title": meta["title"],
                "snippet": snippet[:SNIPPET_MAX], "source": meta["source"], "date": meta["date"],
                "author": meta["author"], "author_role": meta["author_role"], "access": meta["access"],
                "score": None,
            })
            if len(hits) >= k:
                break
        return hits
