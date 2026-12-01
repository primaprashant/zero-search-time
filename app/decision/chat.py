"""Follow-up chat over a finished answer (streams from the ai& OpenAI-compatible endpoint).

    seed_messages(resp, lang, read_doc) -> system prompt grounded in the answer + retrieved docs
    stream_reply(messages)              -> iterator of text chunks

Model: CHAT_MODEL if set, else AIAND_MODEL (gpt-oss-120b by default).
Reasoning effort: CHAT_REASONING_EFFORT (default "low"); dropped if the endpoint rejects it.
"""
from __future__ import annotations

import os
from typing import Callable, Iterator

import openai

from app import config
from app.decision import llm
from app.schema import AnswerResponse

MAX_DOC_CHARS = 3500
MAX_DOCS = 6
HISTORY_TURNS = 12

_reasoning_ok: bool | None = None


def model() -> str:
    return os.getenv("CHAT_MODEL", "").strip() or config.settings.AIAND_MODEL


def effort() -> str:
    return os.getenv("CHAT_REASONING_EFFORT", "low").strip()


def _doc_ids(resp: AnswerResponse) -> list[str]:
    seen: list[str] = []
    for d in [s.doc_id for s in resp.card.sources] + list(resp.card.related_docs) + list(resp.hits):
        if d not in seen:
            seen.append(d)
    return seen[:MAX_DOCS]


def seed_messages(resp: AnswerResponse, lang: str,
                  read_doc: Callable[[str, dict], tuple[str | None, bool]]) -> list[dict]:
    card = resp.card
    docs = []
    for d in _doc_ids(resp):
        text, _ = read_doc(d, resp.hits)
        if text:
            title = resp.hits.get(d, {}).get("title", "")
            docs.append(f"### [{d}] {title}\n{text[:MAX_DOC_CHARS]}")
    summary = card.model_dump_json(exclude={"restricted"}, exclude_none=True)
    reply_lang = "English" if lang == "en" else "Japanese"
    system = (
        "You are the follow-up assistant of an internal knowledge search tool. The user already asked a "
        "question and received the answer card below, built from the company documents below. Answer "
        "follow-up questions using ONLY these documents and the card. Cite documents inline as [doc_id]. "
        "If the documents do not contain the answer, say so plainly and suggest who to ask. "
        f"Be concise and practical. Reply in {reply_lang} unless the user writes in another language.\n\n"
        f"Company: {resp.company}\nUser role: {resp.role}\n"
        f"Original question: {resp.question}\n\n"
        f"## Answer card (JSON)\n{summary}\n\n"
        "## Retrieved documents\n" + ("\n\n".join(docs) or "(none)")
    )
    return [{"role": "system", "content": system}]


def _create_stream(messages: list[dict]):
    global _reasoning_ok
    kw = dict(model=model(), messages=messages, stream=True, temperature=0.3, timeout=60)
    if _reasoning_ok is not False and effort():
        try:
            r = llm.client().chat.completions.create(reasoning_effort=effort(), **kw)
            _reasoning_ok = True
            return r
        except (openai.BadRequestError, openai.UnprocessableEntityError):
            if _reasoning_ok:
                raise
            _reasoning_ok = False
    return llm.client().chat.completions.create(**kw)


def stream_reply(messages: list[dict]) -> Iterator[str]:
    """`messages` = seed system message + chat history (trimmed to the last HISTORY_TURNS)."""
    msgs = messages[:1] + messages[1:][-HISTORY_TURNS:]
    if llm.is_fake():
        yield ("（fake）LLM_MODE=fake のため固定の返信です。Set LLM_MODE=real to chat with "
               f"{model() or 'the model'}.")
        return
    in_think = False
    for chunk in _create_stream(msgs):
        if not chunk.choices:
            continue
        piece = chunk.choices[0].delta.content or ""
        out = ""
        while piece:                                # hide inline <think> blocks some models emit
            if in_think:
                if "</think>" not in piece:
                    break
                in_think, piece = False, piece.split("</think>", 1)[1]
            elif "<think>" in piece:
                head, piece = piece.split("<think>", 1)
                out, in_think = out + head, True
            else:
                out, piece = out + piece, ""
        if out:
            yield out
