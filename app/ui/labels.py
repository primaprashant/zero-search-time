"""JP/EN UI labels. Every string the UI shows goes through `t()`.

The UI language only changes these labels; the answer language follows the question.
"""
from app.types import ROLE_LABELS

LANGS = ("ja", "en")

LABELS: dict[str, dict[str, str]] = {
    # page + sidebar
    "page_title":        {"ja": "探す時間ゼロ AI", "en": "Zero Search Time AI"},
    "tagline":           {"ja": "社内データに限定した、根拠つきの回答",
                          "en": "Cited answers, limited to your company's data"},
    "private_workspace": {"ja": "社内専用 · 役割に応じて表示", "en": "Internal only · role-based access"},
    "settings":          {"ja": "設定", "en": "Settings"},
    "company":           {"ja": "会社（ワークスペース）", "en": "Company (workspace)"},
    "role":              {"ja": "役割（表示権限）", "en": "Role (access)"},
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
    "voice_input":       {"ja": "日本語の音声で質問", "en": "Ask by voice in Japanese"},
    "voice_language":    {"ja": "音声は日本語のみ", "en": "Voice supports Japanese only"},
    "transcribing":      {"ja": "音声を文字に変換しています…", "en": "Transcribing your question…"},
    "voice_empty":       {"ja": "音声を聞き取れませんでした。もう一度お試しください。",
                          "en": "No speech was detected. Please try again."},
    "voice_unavailable": {"ja": "音声サーバーに接続できません。文字での質問は引き続き利用できます。",
                          "en": "The voice server is unavailable. You can still use text search."},
    "demo_questions":    {"ja": "デモ質問", "en": "Demo questions"},
    "no_demo_questions": {"ja": "この会社のデモ質問はありません", "en": "No demo questions for this company"},
    "thinking":          {"ja": "社内文書を探しています…", "en": "Searching company documents…"},
    "empty_question":    {"ja": "質問を入力してください", "en": "Please type a question"},
    "search_sources":    {"ja": "回答には根拠資料を表示", "en": "Every answer includes its sources"},
    "search_keyboard":   {"ja": "Enter キーで質問", "en": "Press Enter to ask"},
    "answer_result":     {"ja": "質問への回答", "en": "Answer to your question"},
    "context_role":      {"ja": "{role}権限", "en": "{role} access"},
    "answer_error":      {"ja": "回答できませんでした: {err}", "en": "Could not answer: {err}"},
    "start_hint":        {"ja": "質問を入力するか、デモ質問をクリックしてください。",
                          "en": "Type a question or click a demo question."},
    # timing
    "elapsed":           {"ja": "{s:.1f}秒で回答", "en": "Answered in {s:.1f} s"},
    "usual":             {"ja": "通常 10–20分", "en": "usually 10–20 min"},
    "cached":            {"ja": "キャッシュ", "en": "Cached"},
    # card
    "answer":            {"ja": "回答", "en": "Answer"},
    "listen":            {"ja": "回答を聞く", "en": "Listen to answer"},
    "stop":              {"ja": "停止", "en": "Stop"},
    "speech_preparing":  {"ja": "回答の音声を用意しています…", "en": "Preparing spoken answer…"},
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
    # follow-up chat
    "chat_title":        {"ja": "この結果についてAIに質問", "en": "Ask follow-up questions"},
    "chat_sub":          {"ja": "回答と{n}件の資料を読み込み済み", "en": "Answer + {n} documents loaded as context"},
    "chat_intro":        {"ja": "検索結果と関連資料を読み込みました。この内容について何でも聞いてください。",
                          "en": "I've loaded the answer and the documents above. Ask me anything about them."},
    "chat_ph":           {"ja": "フォローアップの質問を入力…", "en": "Ask a follow-up question…"},
    "chat_clear":        {"ja": "会話をリセット", "en": "Reset chat"},
    "chat_error":        {"ja": "AIから返信を取得できませんでした: {err}", "en": "Could not get a reply: {err}"},
    "chat_s1":           {"ja": "要点を3行でまとめて", "en": "Summarize this in 3 bullet points"},
    "chat_s2":           {"ja": "まだ決まっていないことは？", "en": "What is still undecided?"},
    "chat_s3":           {"ja": "顧客への説明文を書いて", "en": "Draft a short note to the customer"},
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
    # hero + capabilities
    "hero_kicker":       {"ja": "社内ナレッジ検索 AI", "en": "Company knowledge AI"},
    "hero_title":        {"ja": "探す時間を、ゼロに。", "en": "Zero time spent searching."},
    "hero_sub":          {"ja": "メール・議事録・仕様書・チャットを横断検索。最新情報、根拠資料、次のアクションを一つの画面で確認できます。",
                          "en": "Search mail, minutes, specs and chat. Review current information, sources and next actions in one place."},
    "kb_docs":           {"ja": "{n}件の資料", "en": "{n} documents"},
    "kb_people":         {"ja": "{n}名のメンバー", "en": "{n} people"},
    "kb_visible":        {"ja": "{role}として閲覧可能: {n}件", "en": "Visible as {role}: {n}"},
    "try_these":         {"ja": "質問の例から始める", "en": "Start with an example"},
    "try_next":          {"ja": "ほかの質問を試す", "en": "Try another question"},
    "as_role":           {"ja": "{role}として", "en": "as {role}"},
    "cap_conflict":      {"ja": "食い違いを検出", "en": "Spots conflicts"},
    "cap_quote":         {"ja": "原文から引用", "en": "Quotes the source"},
    "cap_actions":       {"ja": "決定事項とタスク", "en": "Decisions & tasks"},
    "cap_who":           {"ja": "聞くべき人を提案", "en": "Finds who to ask"},
    "cap_lock":          {"ja": "権限を守る", "en": "Respects permissions"},
    "workspace":         {"ja": "ワークスペース", "en": "Workspace"},
    "system":            {"ja": "システム", "en": "System"},
    # answer dashboard
    "kpi_time":          {"ja": "回答までの時間", "en": "Time to answer"},
    "kpi_sources":       {"ja": "根拠資料", "en": "Sources cited"},
    "kpi_conflicts":     {"ja": "食い違い", "en": "Conflicts"},
    "kpi_searched":      {"ja": "検索した候補", "en": "Candidates read"},
    "kpi_unit":          {"ja": "件", "en": ""},
    "kpi_resolved":      {"ja": "最新の情報を採用", "en": "newest applied"},
    "kpi_no_conflict":   {"ja": "矛盾なし", "en": "none found"},
    "kpi_cited":         {"ja": "クリックで原文へ", "en": "click to open"},
    "kpi_steps":         {"ja": "{n}ステップで検索", "en": "{n} search steps"},
    "bar_ai":            {"ja": "探す時間ゼロ AI", "en": "Zero Search Time AI"},
    "bar_manual":        {"ja": "手作業で探す", "en": "Searching by hand"},
    "manual_time":       {"ja": "10–20分", "en": "10–20 min"},
    "status_found":      {"ja": "資料で確認済み", "en": "Verified in documents"},
    "status_notfound":   {"ja": "資料に記載なし", "en": "Not in the documents"},
    "status_restricted": {"ja": "アクセス制限", "en": "Restricted"},
    "restricted_body":   {"ja": "この情報は「{role}」の権限では閲覧できない資料にあります。制限付きの資料は検索にも回答にも使われていません。",
                          "en": "This lives in documents the {role} role cannot open. Restricted documents were never searched or shown."},
    "latest":            {"ja": "最新", "en": "Latest"},
    "superseded":        {"ja": "古い情報", "en": "Superseded"},
    "viewer_quote":      {"ja": "引用箇所", "en": "Cited passage"},
    "viewer_full":       {"ja": "全文", "en": "Full document"},
    "owner":             {"ja": "担当", "en": "Owner"},
    "due":               {"ja": "期限", "en": "Due"},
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
SOURCE_ICONS = {"mail": ":material/mail:", "minutes": ":material/event_note:", "proposal": ":material/slideshow:",
                "spec": ":material/architecture:", "chat": ":material/forum:", "memo": ":material/sticky_note_2:"}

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
