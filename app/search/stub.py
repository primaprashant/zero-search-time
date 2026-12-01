"""StubSearch: canned hits so UI / LLM work can start before the corpus and BM25 exist."""
import re

from app.types import ROLE_CAN_SEE, Company, Role, SearchHit, Source

STUB_HITS: list[SearchHit] = [
    {
        "doc_id": "kakuu/min-002", "company": "kakuu",
        "title": "定例会議 議事録（2026/11/10）",
        "snippet": "議題: 架空商事向けサーバーラック導入の進捗確認。"
                   "納期は 2027/02/15 で合意。設置場所は先方本社 3F サーバールーム。"
                   "次回までに電源工事の見積を取得する。",
        "source": "minutes", "date": "2026-11-10T10:00:00+09:00",
        "author": "佐藤 花子", "author_role": "営業", "access": "all", "score": 1.0,
    },
    {
        "doc_id": "kakuu/mail-005", "company": "kakuu",
        "title": "Re: 納期変更のご相談",
        "snippet": "鈴木様 いつもお世話になっております。"
                   "先方の工事日程の都合により、納期を 2027/03/01 に変更することで承知いたしました。"
                   "社内の手配も合わせて調整いたします。山田",
        "source": "mail", "date": "2026-11-18T14:05:00+09:00",
        "author": "山田 太郎", "author_role": "営業", "access": "all", "score": 1.0,
    },
    {
        "doc_id": "kakuu/spec-002", "company": "kakuu",
        "title": "架空商事 サーバーラック設置仕様書 v2",
        "snippet": "電源要件: 200V/30A×2系統（冗長構成）。"
                   "想定消費電力は 12kW/ラック。ラックサイズは 42U、耐荷重 1,000kg。",
        "source": "spec", "date": "2026-11-12T09:30:00+09:00",
        "author": "高橋 健", "author_role": "技術", "access": "all", "score": 1.0,
    },
    {
        "doc_id": "kakuu/min-003", "company": "kakuu",
        "title": "定例会議 議事録（2026/11/25）",
        "snippet": "決定事項: 納期は 2027/03/01 で確定。"
                   "電源工事は先方手配とし、2027/02/20 までに完了予定。"
                   "搬入経路の事前確認は高橋が担当する。",
        "source": "minutes", "date": "2026-11-25T10:00:00+09:00",
        "author": "佐藤 花子", "author_role": "営業", "access": "all", "score": 1.0,
    },
    {
        "doc_id": "kakuu/memo-001", "company": "kakuu",
        "title": "【社外秘】架空商事 価格条件メモ",
        "snippet": "架空商事向けの値引き率は 12% を上限とする。"
                   "これを超える場合は部長決裁が必要。",
        "source": "memo", "date": "2026-11-15T17:00:00+09:00",
        "author": "伊藤 誠", "author_role": "管理職", "access": "manager", "score": 1.0,
    },
    {
        "doc_id": "mihon/mail-001", "company": "mihon",
        "title": "見本工業様 納期のご連絡",
        "snippet": "見本工業 田中様 ご発注いただいた制御盤の納期は 2027/01/20 となります。"
                   "ご確認のほどよろしくお願いいたします。",
        "source": "mail", "date": "2026-11-08T11:20:00+09:00",
        "author": "中村 翔", "author_role": "営業", "access": "all", "score": 1.0,
    },
    {
        "doc_id": "shisaku/spec-001", "company": "shisaku",
        "title": "試作電機 検査装置 仕様書",
        "snippet": "電源要件: 100V/15A×1系統。納期は 2027/04/10 を予定。"
                   "設置スペースは幅 1,200mm × 奥行 800mm。",
        "source": "spec", "date": "2026-11-05T15:00:00+09:00",
        "author": "小林 優", "author_role": "技術", "access": "all", "score": 1.0,
    },
]

_PUNCT = re.compile(r"[\s、。？！?!「」（）()・：:/,.]+")


def query_terms(query: str) -> set[str]:
    """Naive terms: ASCII words (≥2 chars) + bigrams of non-ASCII runs (Japanese has no spaces)."""
    terms = {w.lower() for w in re.findall(r"[A-Za-z0-9]{2,}", query)}
    for run in _PUNCT.split(query):
        run = re.sub(r"[A-Za-z0-9]", "", run)
        terms.update(run[i:i + 2] for i in range(len(run) - 1))
    return terms


def match_score(query: str, hit: SearchHit) -> int:
    text = (hit["title"] + " " + hit["snippet"]).lower()
    return sum(1 for t in query_terms(query) if t in text)


class StubSearch:
    name = "stub"

    def search(self, query: str, company: Company, role: Role,
               source: Source | None = None, k: int = 8) -> list[SearchHit]:
        visible = [h for h in STUB_HITS
                   if h["company"] == company
                   and h["access"] in ROLE_CAN_SEE[role]
                   and (source is None or h["source"] == source)]
        scored = [(match_score(query, h), h) for h in visible]
        matched = [(s, h) for s, h in scored if s > 0]
        if matched:
            matched.sort(key=lambda sh: (sh[0], sh[1]["date"]), reverse=True)
            return [{**h, "score": float(s)} for s, h in matched[:k]]
        return [dict(h) for h in sorted(visible, key=lambda h: h["date"], reverse=True)[:k]]
