"""JP/EN UI labels. Every string the UI shows goes through `t()`.

The UI language only changes these labels; the answer language follows the question.
"""
from app.types import ROLE_LABELS

LANGS = ("ja", "en")

LABELS: dict[str, dict[str, str]] = {
    # page + sidebar
    "page_title":        {"ja": "探す時間ゼロ AI", "en": "Zero Search Time AI"},
    "tagline":           {"ja": "社内の資料・メール・議事録から、根拠つきで即答します",
                          "en": "Instant, cited answers from your company's docs, mail and minutes"},
    "settings":          {"ja": "設定", "en": "Settings"},
    "company":           {"ja": "会社（ワークスペース）", "en": "Company (workspace)"},
    "role":              {"ja": "あなたの役割", "en": "Your role"},
    "ui_lang":           {"ja": "表示言語", "en": "UI language"},
    "backend":           {"ja": "検索", "en": "Search"},
    "llm":               {"ja": "LLM", "en": "LLM"},
    "cache_mode":        {"ja": "キャッシュ", "en": "Cache"},
    "reindex":           {"ja": "再インデックス", "en": "Re-index"},
    "reindex_help":      {"ja": "make ingest を実行し、検索インデックスを読み直します",
                          "en": "Runs make ingest and reloads the search index"},
    "reindex_running":   {"ja": "再インデックス中…", "en": "Re-indexing…"},
    "reindex_ok":        {"ja": "再インデックス完了", "en": "Re-index finished"},
    "reindex_failed":    {"ja": "make ingest が失敗しました（インデックスの再読込は実行済み）",
                          "en": "make ingest failed (index reload still ran)"},
    "reindex_log":       {"ja": "実行ログ", "en": "Output"},
    "reindex_reloaded":  {"ja": "再読込: {what}", "en": "Reloaded: {what}"},
    "reindex_nothing":   {"ja": "再読込できるインデックスがありません", "en": "Nothing to reload"},
    # question
    "question":          {"ja": "質問", "en": "Question"},
    "question_ph":       {"ja": "例: 架空商事案件の納期は？", "en": "e.g. 架空商事案件の納期は？"},
    "ask":               {"ja": "質問する", "en": "Ask"},
    "demo_questions":    {"ja": "デモ質問", "en": "Demo questions"},
    "no_demo_questions": {"ja": "この会社のデモ質問はありません", "en": "No demo questions for this company"},
    "thinking":          {"ja": "社内文書を探しています…", "en": "Searching company documents…"},
    "empty_question":    {"ja": "質問を入力してください", "en": "Please type a question"},
    "answer_error":      {"ja": "回答できませんでした: {err}", "en": "Could not answer: {err}"},
    "start_hint":        {"ja": "質問を入力するか、デモ質問をクリックしてください。",
                          "en": "Type a question or click a demo question."},
    # timing
    "elapsed":           {"ja": "{s:.1f}秒で回答", "en": "Answered in {s:.1f} s"},
    "usual":             {"ja": "通常 10–20分", "en": "usually 10–20 min"},
    "cached":            {"ja": "キャッシュ", "en": "Cached"},
    # card
    "answer":            {"ja": "回答", "en": "Answer"},
    "restricted_title":  {"ja": "アクセス制限: この情報はあなたの役割では表示できません",
                          "en": "Restricted: this information is not available to your role"},
    "not_found_title":   {"ja": "資料に記載が見つかりませんでした", "en": "Not found in the documents"},
    "conflicts":         {"ja": "情報の食い違い（新しい方を採用）", "en": "Conflicting information (newest wins)"},
    "older":             {"ja": "旧", "en": "Old"},
    "newer":             {"ja": "最新", "en": "Latest"},
    "decisions":         {"ja": "決定事項", "en": "Decisions"},
    "cautions":          {"ja": "注意点", "en": "Cautions"},
    "next_actions":      {"ja": "次のアクション", "en": "Next actions"},
    "col_action":        {"ja": "アクション", "en": "Action"},
    "col_owner":         {"ja": "担当", "en": "Owner"},
    "col_due":           {"ja": "期限", "en": "Due"},
    "draft_email":       {"ja": "メール文案を作成", "en": "Draft email"},
    "draft_title":       {"ja": "メール文案: {action}", "en": "Email draft: {action}"},
    "draft_error":       {"ja": "文案を作成できませんでした: {err}", "en": "Could not draft the email: {err}"},
    "ask_who":           {"ja": "誰に聞けばいい？", "en": "Who to ask"},
    "unknown":           {"ja": "未定", "en": "TBD"},
    # sources
    "sources":           {"ja": "根拠資料", "en": "Sources"},
    "no_sources":        {"ja": "根拠資料はありません", "en": "No sources"},
    "source_pick":       {"ja": "資料をクリックすると原文を表示します", "en": "Click a source to open the document"},
    "viewer_title":      {"ja": "原文: {title}", "en": "Document: {title}"},
    "snippet_only":      {"ja": "全文を読めないため、検索スニペットを表示しています",
                          "en": "Full text unavailable; showing the search snippet"},
    "doc_missing":       {"ja": "この資料の本文を表示できません", "en": "This document cannot be shown"},
    "quote_not_found":   {"ja": "引用箇所は原文中に見つかりませんでした", "en": "The quote was not found verbatim in the document"},
    # trail
    "trail":             {"ja": "検索の経緯", "en": "Search trail"},
    "n_results":         {"ja": "{n}件", "en": "{n} hits"},
    "ms":                {"ja": "{ms} ms", "en": "{ms} ms"},
    # notices
    "notice_no_corpus":  {"ja": "全文ビューアは未対応のため、検索スニペットを表示します",
                          "en": "Full-text viewer not available yet; snippets are shown instead"},
    "notice_no_draft":   {"ja": "メール文案の作成は未対応です", "en": "Email drafts are not available yet"},
}

SOURCE_LABELS: dict[str, dict[str, str]] = {
    "mail":     {"ja": "メール", "en": "Mail"},
    "minutes":  {"ja": "議事録", "en": "Minutes"},
    "proposal": {"ja": "提案書", "en": "Proposal"},
    "spec":     {"ja": "仕様書", "en": "Spec"},
    "chat":     {"ja": "チャット", "en": "Chat"},
    "memo":     {"ja": "メモ", "en": "Memo"},
}
SOURCE_ICONS = {"mail": "📧", "minutes": "📝", "proposal": "📄", "spec": "📐", "chat": "💬", "memo": "🗒️"}

ROLE_LABELS_EN = {"sales": "Sales", "tech": "Engineering", "manager": "Manager"}
LANG_LABELS = {"ja": "日本語", "en": "English"}


def t(key: str, lang: str = "ja", **kw) -> str:
    entry = LABELS.get(key)
    if entry is None:
        return key
    text = entry.get(lang) or entry["ja"]
    return text.format(**kw) if kw else text


def role_label(role: str, lang: str = "ja") -> str:
    return ROLE_LABELS_EN.get(role, role) if lang == "en" else ROLE_LABELS.get(role, role)


def source_label(source: str | None, lang: str = "ja") -> str:
    if not source:
        return ""
    return SOURCE_LABELS.get(source, {}).get(lang, source)
