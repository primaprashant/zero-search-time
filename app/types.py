from typing import Literal, Protocol, TypedDict

Company = str                                        # corpus folder name: "kakuu" | "mihon" | "shisaku"
Role = Literal["sales", "tech", "manager"]          # 営業 / 技術 / 管理職
Source = Literal["mail", "minutes", "proposal", "spec", "chat", "memo"]
Access = Literal["all", "sales", "tech", "manager"]

ROLE_LABELS = {"sales": "営業", "tech": "技術", "manager": "管理職"}
ROLE_CAN_SEE: dict[str, set[str]] = {
    "sales":   {"all", "sales"},
    "tech":    {"all", "tech"},
    "manager": {"all", "sales", "tech", "manager"},
}

def scope_tag(company: str, access: str, doc_type: str | None = None) -> str:
    """Onyx filter tag value (§2.1). key "scope" without doc_type, "scope_type" with it."""
    return f"{company}.{access}" + (f".{doc_type}" if doc_type else "")   # "kakuu.all", "kakuu.all.mail"

class CompanyInfo(TypedDict):
    company: Company; name_ja: str; name_en: str

class DocMeta(TypedDict):
    doc_id: str          # "kakuu/mail-003" = "<company>/<file stem>"; globally unique
    company: Company     # from the folder name, never typed by authors
    title: str
    source: Source
    date: str            # ISO 8601 with +09:00, e.g. "2026-11-18T14:05:00+09:00"
    author: str          # "山田 太郎"
    author_role: str     # "営業" / "技術" / "管理職" / "顧客"
    access: Access
    link: str            # "https://corpus.local/kakuu/mail-003"  (stable ID for the Onyx join)
    path: str            # "corpus/kakuu/mail/mail-003.md"

class Person(TypedDict):
    name: str; role: str; dept: str; topics: list[str]   # topics in Japanese

class SearchHit(TypedDict):
    doc_id: str
    company: Company
    title: str
    snippet: str         # ≤ 600 chars, original Japanese
    source: Source
    date: str
    author: str
    author_role: str
    access: Access
    score: float | None  # None for Onyx (rank order only)

class SearchBackend(Protocol):
    name: str            # "onyx" | "bm25" | "stub"
    def search(self, query: str, company: Company, role: Role,
               source: Source | None = None, k: int = 8) -> list[SearchHit]:
        """Return ≤k hits, best first, ONLY docs of `company` that `role` can see. One hit per doc_id."""
        ...

# Restricted-doc detection is NOT a backend method: guard.py always runs it on the local
# corpus (BM25 over this company's docs the role can't see) so it costs no extra Onyx/ai& call.
def count_restricted(query: str, company: Company, role: Role) -> int: ...   # app/decision/guard.py
