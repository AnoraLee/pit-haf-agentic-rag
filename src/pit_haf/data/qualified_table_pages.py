"""Require a scoped statement caption on the same page before numeric page ranking."""

import json

from pit_haf.data import table_page_policy as old
from pit_haf.data.financial_sections import contains, normalized

PROFILE = "configs/qualified_table_pages_v0_10.json"
RULES = {
    "protocol": "qualified_table_pages_v0.10",
    "status": "development_not_frozen",
    "max_caption_lines": 12,
    "max_caption_window_lines": 3,
    "max_caption_words": 45,
    "require_caption_before_year_header": True,
    "require_unambiguous_scope": True,
    "numeric_topics": ["income", "revenue", "assets", "cash"],
    "header_policy": "year_tokens_and_column_label_words_only",
    "unit_header_label_words": ["ma", "so", "thuyet", "minh"],
    "allow_cross_page_scope": False,
    "allow_numeric_rescaling": False,
}
TITLES = (
    "bang can doi ke toan",
    "bao cao ket qua",
    "bao cao luu chuyen",
    "thuyet minh bao cao tai chinh",
    "bao cao tinh hinh tai chinh",
)


def load_policy(root):
    policy = json.loads((root / PROFILE).read_bytes())
    if policy != RULES:
        raise ValueError("Unknown qualified table page policy")
    return policy


def check(page, year, topic, year_policy, policy):
    result = old.page_check(page, year, topic, year_policy)
    if topic not in policy["numeric_topics"] or not result["eligible"]:
        return {**result, "statement_captions": []}
    lines = page.text.splitlines()
    first_header = min((h["line_index"] for h in result["column_headers"]), default=0)
    matches = []
    for i in range(min(first_header, policy["max_caption_lines"])):
        if not normalized(lines[i]).startswith(TITLES):
            continue
        for count in range(1, policy["max_caption_window_lines"] + 1):
            if i + count > first_header:
                break
            text = " ".join(lines[i : i + count])
            if len(text.split()) > policy["max_caption_words"]:
                break
            scopes = [
                value
                for phrase, value in [("hop nhat", "consolidated"), ("rieng le", "parent")]
                if contains(normalized(text), phrase)
            ]
            if scopes:
                matches.append(
                    {"line_index": i, "line_count": count, "text": text, "scopes": scopes}
                )
                break
    scopes = {scope for row in matches for scope in row["scopes"]}
    eligible = len(scopes) == 1
    return {
        **result,
        "eligible": eligible,
        "statement_captions": matches,
        "reason": "same_page_statement_scope_and_year"
        if eligible
        else "missing_or_ambiguous_statement_caption",
    }


def gate(root):
    policy, year_policy = load_policy(root), old.load_policy(root)
    return lambda page, year, topic: check(page, year, topic, year_policy, policy)
