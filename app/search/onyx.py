"""OnyxSearch: SearchBackend over Onyx v5.1.4 (plan §0, §2.1, §3 A5).

Default path `POST /api/admin/search` (ONYX_SEARCH_PATH=auto): pure retrieval, no LLM, ~0.1 s.
Its `blurb` is only the first ~150 chars of a chunk, so the snippet is the best-matching chunk of
the doc's local copy (corpus/, same text Onyx indexed). `/search` (LLM query expansion + LLM section
selection: 10–25 s per call, often 1 result) stays available via ONYX_SEARCH_PATH=/search.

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
SEARCH_RAW = "/search/raw"          # not in v5.1.4 (main only: no LLM)
ADMIN_SEARCH = "/admin/search"      # v5.1.4: retrieval only, no LLM; works with the read:search PAT
PATHS = (ADMIN_SEARCH, SEARCH_RAW, SEARCH)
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
        if settings.ONYX_SEARCH_PATH in PATHS:
            type(self)._path = settings.ONYX_SEARCH_PATH

    def _call(self, path: str, query: str, tags: list[dict]) -> httpx.Response:
        if path == ADMIN_SEARCH:
            return self._client.post(path, json={"query": query, "filters": {"tags": tags}})
        return self._client.post(path, json={"query": query, "tags": tags, "skip_query_expansion": True})

    def _post(self, query: str, tags: list[dict]) -> list[dict]:
        """[{link, content}] in Onyx rank order. auto: first path that exists (probed once, cached)."""
        cls = type(self)
        for path in ([cls._path] if cls._path else PATHS):
            r = self._call(path, query, tags)
            if cls._path is None and r.status_code in (401, 403, 404, 405) and path != SEARCH:
                continue
            r.raise_for_status()
            cls._path = path
            data = r.json()
            if path == ADMIN_SEARCH:
                return [{"link": d.get("link"), "content": None} for d in data.get("documents", [])]
            return data.get("results", [])
        return []

    def search(self, query: str, company: Company, role: Role,
               source: Source | None = None, k: int = 8) -> list[SearchHit]:
        query = query.strip()[:2048]
        if not query or k <= 0:
            return []
        results = self._post(query, build_tags(company, role, source))
        index = self._index if self._index is not None else load_index()
        local = None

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
            if res.get("content") is None:                    # /admin/search: no chunk text
                local = local if local is not None else _best_chunks(query, company, results, index)
                snippet = local.get(doc_id, "")
            else:
                snippet = _FILE_EXCERPT.sub("", res["content"], count=1).strip()
            hits.append({
                "doc_id": doc_id, "company": meta["company"], "title": meta["title"],
                "snippet": snippet[:SNIPPET_MAX], "source": meta["source"], "date": meta["date"],
                "author": meta["author"], "author_role": meta["author_role"], "access": meta["access"],
                "score": None,
            })
            if len(hits) >= k:
                break
        return hits


def _best_chunks(query: str, company: Company, results: list[dict],
                 index: dict[str, DocMeta]) -> dict[str, str]:
    """doc_id -> best BM25 chunk of the local copy (first chunk when no term matches)."""
    from app.search.local_bm25 import chunk_text, shared

    ids = {d for d in (doc_id_from_link(r.get("link")) for r in results) if d in index}
    try:
        ranked = shared().rank_accesses(query, company, {index[d]["access"] for d in ids})
        best = {d: chunk for d, _, chunk in ranked if d in ids}
        from app import corpus
        for d in ids - best.keys():
            best[d] = (chunk_text(corpus.read_doc(d)) or [""])[0]
        return best
    except (OSError, KeyError, ValueError):
        return {}
