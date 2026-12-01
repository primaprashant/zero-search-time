import time

from app.decision.fake import fake_answer
from app.schema import AnswerResponse
from app.search import get_backend
from app.types import Company, Role


# Workstream C replaces the body; the signature is frozen.
def answer(question: str, company: Company, role: Role) -> AnswerResponse:
    t0 = time.perf_counter()
    backend = get_backend()
    hits = backend.search(question, company, role)
    resp = fake_answer(question, company, role, hits)   # regardless of LLM_MODE, for now
    return resp.model_copy(update={"elapsed_s": round(time.perf_counter() - t0, 3),
                                   "backend": backend.name})
