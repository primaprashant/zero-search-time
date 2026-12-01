from pydantic import BaseModel

class SourceRef(BaseModel):    doc_id: str; quote: str             # quote = verbatim Japanese from the doc
class Decision(BaseModel):     text: str; doc_id: str; date: str
class NextAction(BaseModel):   action: str; owner: str | None = None; due: str | None = None
class ConflictSide(BaseModel): doc_id: str; date: str; value: str
class Conflict(BaseModel):     topic: str; older: ConflictSide; newer: ConflictSide
class AskWho(BaseModel):       name: str; role: str; reason: str

class AnswerCard(BaseModel):           # produced by the LLM (fields below `ask_who`)
    answer: str
    found: bool
    sources: list[SourceRef] = []
    related_docs: list[str] = []        # doc_ids
    decisions: list[Decision] = []
    cautions: list[str] = []
    conflicts: list[Conflict] = []
    next_actions: list[NextAction] = []
    ask_who: AskWho | None = None
    restricted: bool = False            # set by guard.py, never by the LLM

class TrailStep(BaseModel):
    step: int
    action: str                         # "search" | "open_doc" | "answer"
    query: str | None = None
    source: str | None = None
    doc_id: str | None = None
    n_results: int | None = None
    ms: int
    label_ja: str                       # 「メールを検索: 納期」 / 「mail-005 を開く」
    label_en: str

class AnswerResponse(BaseModel):
    question: str
    company: str
    role: str
    lang: str                           # "ja" | "en"
    card: AnswerCard
    trail: list[TrailStep]
    hits: dict[str, dict]               # doc_id -> SearchHit, for source chips
    elapsed_s: float
    backend: str
    cached: bool = False
