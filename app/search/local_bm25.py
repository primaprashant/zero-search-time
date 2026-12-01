"""LocalBM25Search: offline SearchBackend over corpus/index.json (plan §2.1, §3 D2).

- One `rank_bm25.BM25Okapi` index (Lucene IDF, see BM25) per company over that company's chunks (all access levels),
  built lazily. A search never touches another company's index.
- Role (and optional source) filter BEFORE ranking: only the chunks of docs the role can see are
  scored (`get_batch_scores` on that subset), so restricted text never enters the ranking.
- Paragraph chunks of ~400 chars; tokens = character bigrams of non-ASCII runs + ASCII words,
  after NFKC (full-width ２００Ｖ == 200V). The title is added to every chunk's tokens.
- One hit per doc_id: its best chunk is the snippet (≤ 600 chars). `score` = best chunk's BM25 score
  + 0.5 × the doc's second-best chunk (minutes put 決定事項 and アクション in different chunks).
- Queries with a recency word (前回, 最新, 直近, latest, …) get up to +20% for the newest docs.
"""
import math
import re
import threading
import unicodedata
from dataclasses import dataclass, field
from datetime import datetime

from rank_bm25 import BM25Okapi

from app import corpus
from app.types import ROLE_CAN_SEE, Company, DocMeta, Role, SearchHit, Source

CHUNK_CHARS = 400
SNIPPET_MAX = 600
SECOND_CHUNK_WEIGHT = 0.5
RECENCY_BOOST = 0.2
_RECENCY = re.compile(r"前回|最新|最近|直近|今回|この前|last|latest|recent", re.I)

_ASCII_WORD = re.compile(r"[a-z0-9]+(?:\.[0-9]+)?")
_SPLIT = re.compile(r"[\sa-z0-9\W_]+")          # non-ASCII runs: everything that isn't a word char/ASCII
_PARA = re.compile(r"\n\s*\n")
_SENT = re.compile(r"(?<=[。！？!?\n])")


def _epoch(iso: str) -> float:
    return datetime.fromisoformat(iso).timestamp()


def normalize(text: str) -> str:
    return unicodedata.normalize("NFKC", text).lower()


def tokenize(text: str) -> list[str]:
    """ASCII words + character bigrams of each non-ASCII run (single chars kept as unigrams)."""
    t = normalize(text)
    tokens = _ASCII_WORD.findall(t)
    for run in _SPLIT.split(t):
        if len(run) == 1:
            tokens.append(run)
        else:
            tokens.extend(run[i:i + 2] for i in range(len(run) - 1))
    return tokens


def _pieces(paragraph: str, size: int) -> list[str]:
    """Split one long paragraph at sentence ends; hard-cut sentences longer than `size`."""
    out: list[str] = []
    cur = ""
    for sent in (s for s in _SENT.split(paragraph) if s):
        while len(sent) > size:
            if cur:
                out.append(cur)
                cur = ""
            out.append(sent[:size])
            sent = sent[size:]
        if cur and len(cur) + len(sent) > size:
            out.append(cur)
            cur = ""
        cur += sent
    if cur:
        out.append(cur)
    return out


def chunk_text(body: str, size: int = CHUNK_CHARS) -> list[str]:
    """Merge consecutive paragraphs up to ~size chars; split longer paragraphs by sentence."""
    chunks: list[str] = []
    cur = ""
    for para in (p.strip() for p in _PARA.split(body)):
        if not para:
            continue
        for piece in (_pieces(para, size) if len(para) > size else [para]):
            if cur and len(cur) + 1 + len(piece) > size:
                chunks.append(cur)
                cur = ""
            cur = f"{cur}\n{piece}" if cur else piece
    if cur:
        chunks.append(cur)
    return [c.strip() for c in chunks if c.strip()]


class BM25(BM25Okapi):
    """BM25Okapi with Lucene's IDF, log(1 + (N - n + 0.5) / (n + 0.5)), which is always > 0.
    Plain Okapi IDF is 0 for a term in half the chunks and negative above that, which zeroes out
    「納期」 in a 5-doc company; the epsilon floor only patches the negative case."""

    def _calc_idf(self, nd):
        for word, freq in nd.items():
            self.idf[word] = math.log(1 + (self.corpus_size - freq + 0.5) / (freq + 0.5))


@dataclass
class CompanyIndex:
    company: Company
    chunks: list[str] = field(default_factory=list)
    chunk_doc: list[str] = field(default_factory=list)     # chunk i -> doc_id
    bm25: BM25 | None = None

    def rank(self, query: str, metas: dict[str, DocMeta], keep) -> list[tuple[str, float, int]]:
        """(doc_id, best score, best chunk) for docs where keep(meta) is true, best first; score > 0 only."""
        q = tokenize(query)
        ids = [i for i, d in enumerate(self.chunk_doc) if keep(metas[d])]
        if not q or not ids or self.bm25 is None:
            return []
        scores = self.bm25.get_batch_scores(q, ids)
        per_doc: dict[str, list[tuple[float, int]]] = {}
        for i, s in zip(ids, scores):
            if s > 0:
                per_doc.setdefault(self.chunk_doc[i], []).append((float(s), i))
        best: dict[str, tuple[float, int]] = {}
        for d, cs in per_doc.items():
            cs.sort(reverse=True)
            second = cs[1][0] if len(cs) > 1 else 0.0
            best[d] = (cs[0][0] + SECOND_CHUNK_WEIGHT * second, cs[0][1])
        if best and _RECENCY.search(query):
            dates = sorted(metas[d]["date"] for d in best)
            span = [_epoch(dates[0]), _epoch(dates[-1])]
            for d, (s, i) in best.items():
                r = (_epoch(metas[d]["date"]) - span[0]) / (span[1] - span[0]) if span[1] > span[0] else 0.0
                best[d] = (s * (1 + RECENCY_BOOST * r), i)
        ranked = sorted(best.items(), key=lambda kv: (kv[1][0], metas[kv[0]]["date"]), reverse=True)
        return [(d, s, i) for d, (s, i) in ranked]


def build_company_index(company: Company, index: dict[str, DocMeta]) -> CompanyIndex:
    ci = CompanyIndex(company)
    tokenized: list[list[str]] = []
    for doc_id, meta in sorted(index.items()):
        if meta["company"] != company:
            continue
        title_tokens = tokenize(meta["title"])
        for chunk in chunk_text(corpus.read_doc(doc_id)) or [meta["title"]]:
            ci.chunks.append(chunk)
            ci.chunk_doc.append(doc_id)
            tokenized.append(title_tokens + tokenize(chunk))
    if tokenized:
        ci.bm25 = BM25(tokenized)
    return ci


class LocalBM25Search:
    name = "bm25"

    def __init__(self) -> None:
        self._lock = threading.Lock()
        self._index_obj: dict[str, DocMeta] | None = None   # the load_index() dict the cache was built from
        self._companies: dict[Company, CompanyIndex] = {}

    def reload(self) -> None:
        """Re-read index.json and drop every company index (UI 再インデックス button)."""
        corpus.reload()
        with self._lock:
            self._index_obj = None
            self._companies = {}

    def company_index(self, company: Company) -> tuple[CompanyIndex, dict[str, DocMeta]]:
        metas = corpus.load_index()
        with self._lock:
            if metas is not self._index_obj:                 # corpus.reload() happened elsewhere
                self._index_obj, self._companies = metas, {}
            if company not in self._companies:
                self._companies[company] = build_company_index(company, metas)
            return self._companies[company], metas

    def rank_accesses(self, query: str, company: Company, accesses: set[str],
                      source: Source | None = None) -> list[tuple[str, float, str]]:
        """(doc_id, score, best chunk) over this company's docs whose access is in `accesses`."""
        ci, metas = self.company_index(company)

        def keep(m: DocMeta) -> bool:
            return (m["company"] == company and m["access"] in accesses
                    and (source is None or m["source"] == source))

        return [(d, s, ci.chunks[i]) for d, s, i in ci.rank(query, metas, keep)]

    def search(self, query: str, company: Company, role: Role,
               source: Source | None = None, k: int = 8) -> list[SearchHit]:
        if k <= 0 or not (query or "").strip():
            return []
        _, metas = self.company_index(company)
        hits: list[SearchHit] = []
        for doc_id, score, chunk in self.rank_accesses(query, company, ROLE_CAN_SEE.get(role, set()), source):
            meta = metas[doc_id]
            if not corpus.allowed(meta, company, role):      # belt and braces; filter already applied
                continue
            hits.append({
                "doc_id": doc_id, "company": meta["company"], "title": meta["title"],
                "snippet": chunk[:SNIPPET_MAX], "source": meta["source"], "date": meta["date"],
                "author": meta["author"], "author_role": meta["author_role"], "access": meta["access"],
                "score": round(score, 4),
            })
            if len(hits) >= k:
                break
        return hits


_SHARED: LocalBM25Search | None = None


def shared() -> LocalBM25Search:
    """Process-wide instance, so the per-company chunk index is built once (OnyxSearch snippets)."""
    global _SHARED
    if _SHARED is None:
        _SHARED = LocalBM25Search()
    return _SHARED
