"""Keep shuffled answer positions stable throughout a test presentation."""

import re
from secrets import SystemRandom


# Reordering these exercises could change the meaning of a source answer.
POSITION_REFERENCE = re.compile(
    r"\b(?:all|none|both|any|each|either|neither)\s+"
    r"(?:(?:of|the|these|those|answers?|options?|choices?|statements?)\s+){0,4}(?:above|below)\b"
    r"|\b(?:first|second|third|fourth|last|previous)\s+(?:options?|answers?|choices?)\b"
    r"|\b(?:options?|choices?|answers?|variants?)\s+\(?[A-Ja-j]\)?\b"
    r"|\b[A-Ja-j]\)?\s+(?:and|or|&)\s+\(?[A-Ja-j]\b",
    re.IGNORECASE,
)


def option_order(public: dict) -> list[str]:
    options = public["options"]
    order = [option["id"] for option in options]
    text = "\n".join([public["question_text"], *(o["text"] for o in options)])
    if not POSITION_REFERENCE.search(text):
        SystemRandom().shuffle(order)
    return order


def presented_question(public: dict, request: dict) -> dict:
    order = request.get("_option_order")
    if order is None:
        # Existing presentations retain the order the student originally saw.
        return public
    options = {option["id"]: option for option in public["options"]}
    return {**public, "options": [options[option_id] for option_id in order]}


def option_labels(public: dict) -> dict[str, str]:
    return {
        option["id"]: f"Option {chr(ord('A') + index)}"
        for index, option in enumerate(public["options"])
    }


def normalize_option_references(feedback: str) -> str:
    """Normalize option references without altering code or ordinary copyright notices."""

    def normalize_text(text: str) -> str:
        text = re.sub(
            r"\b(?!(?i:answer)\s+a\b(?!\)))(?i:option|choice|variant|answer)\s+"
            r"(?:\(([a-jA-J])\)|([a-jA-J])\b\)?|©)",
            lambda match: f"Option {(match[1] or match[2] or 'C').upper()}",
            text,
        )
        text = re.sub(
            r"(?<!\w)(?:\(([A-Ja-j])\)|©)(?=\s+(?:is|was|would|means|because|does)\b)",
            lambda match: f"Option {(match[1] or 'C').upper()}",
            text,
        )
        return re.sub(
            r"(?m)^(\s*(?:[-*]\s+)?(?:\*\*)?)(?:\(([A-Ja-j])\)|([A-Ja-j])[.)]|©(?!\s*\d{4}\b))(?=\s|[:*])",
            lambda match: f"{match[1]}Option {(match[2] or match[3] or 'C').upper()}",
            text,
        )

    # Markdown code can contain literal (c), identifiers, or copyright symbols.
    parts = re.split(r"(```[\s\S]*?```|`[^`\n]*`)", feedback)
    return "".join(
        part if index % 2 else normalize_text(part) for index, part in enumerate(parts)
    )
