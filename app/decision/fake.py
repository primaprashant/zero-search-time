"""Canned but realistic AnswerResponse (LLM_MODE=fake). Exercises every field of the card."""
import re

from app.schema import (AnswerCard, AnswerResponse, AskWho, Conflict, ConflictSide,
                        Decision, NextAction, SourceRef, TrailStep)
from app.search.stub import match_score
from app.types import Company, Role, SearchHit

_JA = re.compile(r"[぀-ヿ㐀-鿿ｦ-ﾟ]")

ASK_WHO = {
    "kakuu": AskWho(name="佐藤 花子", role="営業", reason="架空商事案件の担当営業で、定例会議を主催しています。"),
    "mihon": AskWho(name="中村 翔", role="営業", reason="見本工業様の窓口担当です。"),
    "shisaku": AskWho(name="小林 優", role="技術", reason="試作電機の検査装置仕様の担当です。"),
}


def detect_lang(text: str) -> str:
    return "ja" if _JA.search(text) else "en"


def _quote(hits: dict[str, dict], doc_id: str, needle: str) -> str:
    """Return `needle` only if it is verbatim in the hit's snippet (fallback: snippet head)."""
    snippet = hits.get(doc_id, {}).get("snippet", "")
    return needle if needle in snippet else snippet[:80]


def _trail(question: str, hits: list[SearchHit], doc_id: str | None) -> list[TrailStep]:
    steps = [TrailStep(step=1, action="search", query=question, n_results=len(hits), ms=420,
                       label_ja=f"社内文書を検索: {question}", label_en=f"Search documents: {question}")]
    if doc_id:
        short = doc_id.split("/", 1)[-1]
        steps.append(TrailStep(step=2, action="open_doc", doc_id=doc_id, ms=35,
                               label_ja=f"{short} を開く", label_en=f"Open {short}"))
    steps.append(TrailStep(step=len(steps) + 1, action="answer", ms=1800,
                           label_ja="回答を作成", label_en="Write answer"))
    return steps


def _kakuu_nouki(hits: dict[str, dict]) -> AnswerCard:
    return AnswerCard(
        answer="架空商事案件の納期は 2027/03/01 です。当初 2027/02/15 でしたが、"
               "11/18 のメールで変更され、11/25 の定例会議で確定しました。",
        found=True,
        sources=[
            SourceRef(doc_id="kakuu/mail-005",
                      quote=_quote(hits, "kakuu/mail-005", "納期を 2027/03/01 に変更することで承知いたしました。")),
            SourceRef(doc_id="kakuu/min-003",
                      quote=_quote(hits, "kakuu/min-003", "決定事項: 納期は 2027/03/01 で確定。")),
            SourceRef(doc_id="kakuu/min-002",
                      quote=_quote(hits, "kakuu/min-002", "納期は 2027/02/15 で合意。")),
        ],
        related_docs=["kakuu/spec-002"],
        decisions=[
            Decision(text="納期は 2027/03/01 で確定", doc_id="kakuu/min-003", date="2026-11-25"),
            Decision(text="電源工事は先方手配（2027/02/20 までに完了予定）", doc_id="kakuu/min-003", date="2026-11-25"),
        ],
        cautions=[
            "11/10 の議事録（2027/02/15）は古い情報です。最新は 2027/03/01 です。",
            "電源工事（200V/30A×2系統）が 2027/02/20 までに終わらないと納期に影響します。",
        ],
        conflicts=[Conflict(
            topic="納期",
            older=ConflictSide(doc_id="kakuu/min-002", date="2026-11-10", value="2027/02/15"),
            newer=ConflictSide(doc_id="kakuu/mail-005", date="2026-11-18", value="2027/03/01"),
        )],
        next_actions=[
            NextAction(action="搬入経路の事前確認", owner="高橋 健", due="2027-02-10"),
            NextAction(action="先方の電源工事完了を確認", owner="山田 太郎", due="2027-02-20"),
        ],
        ask_who=ASK_WHO["kakuu"],
    )


def fake_answer(question: str, company: Company, role: Role, hits: list[SearchHit]) -> AnswerResponse:
    lang = detect_lang(question)
    hit_map = {h["doc_id"]: dict(h) for h in hits}
    ask_who = ASK_WHO.get(company)
    open_doc: str | None = None

    if role != "manager" and "値引" in question:
        card = AnswerCard(
            answer="この情報は管理職向けの資料にあります。管理職にご確認ください。" if lang == "ja"
            else "This information is in a manager-only document. Please ask a manager.",
            found=False, restricted=True, ask_who=ask_who)
    elif company == "kakuu" and ("納期" in question or "deadline" in question.lower()
                                 or "delivery" in question.lower()):
        card = _kakuu_nouki(hit_map)
        open_doc = "kakuu/mail-005"
    else:
        matched = [h for h in hits if match_score(question, h) > 0]
        if matched:
            top = matched[0]
            open_doc = top["doc_id"]
            quote = top["snippet"].split("。")[0] + ("。" if "。" in top["snippet"] else "")
            card = AnswerCard(
                answer=f"「{top['title']}」によると: {quote}",
                found=True,
                sources=[SourceRef(doc_id=top["doc_id"], quote=quote)],
                related_docs=[h["doc_id"] for h in matched[1:4]],
                cautions=["スタブ検索による簡易回答です。"],
                next_actions=[NextAction(action="原文を確認する", owner=top["author"])],
                ask_who=ask_who)
        else:
            card = AnswerCard(
                answer="該当する資料が見つかりませんでした。担当者にご確認ください。" if lang == "ja"
                else "No matching documents found. Please ask the person in charge.",
                found=False,
                ask_who=ask_who or AskWho(name="不明", role="-", reason="担当者情報がありません。"))

    return AnswerResponse(
        question=question, company=company, role=role, lang=lang, card=card,
        trail=_trail(question, hits, open_doc), hits=hit_map, elapsed_s=0.0, backend="")
