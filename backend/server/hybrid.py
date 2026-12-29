import re

MOODS = {
    "very low": 1,
    "low": 2,
    "okay": 3,
    "good": 4,
    "very good": 5,
}

NUMBER = r"[+-]?[0-9]{1,3}(?:\.[0-9]{1,2})?"

PATTERNS = {
    "mood": rf"({NUMBER})",
    "pain": rf"(?:pain\s+)?({NUMBER})(?:\s*/\s*10)?",
    "sleep_hours": rf"({NUMBER})(?:\s*(?:h|hr|hrs|hour|hours))?",
}


def try_local(topic, text):
    """Extract simple, unambiguous answers locally."""

    token = re.sub(
        r"[.!]$", "", text.strip().casefold()
    ).strip()

    field = topic
    intent = "answer"

    clarify = {
        "intent": "clarify",
        "advice": False,
        "updates": [],
    }

    # Handle explicit corrections during review.
    if topic == "review":

        # A number alone does not identify which field to edit.
        if re.fullmatch(NUMBER, token):
            return clarify

        edit = re.fullmatch(
            r"(pain|mood|sleep)\s+(.+)",
            token,
        )

        if not edit:
            return None

        field, token = edit.groups()

        if field == "sleep":
            field = "sleep_hours"

        intent = "correct"

    # Handle exact mood labels.
    if field == "mood" and token in MOODS:
        value = MOODS[token]

    # Handle supported numerical answers.
    elif field in PATTERNS:

        match = re.fullmatch(
            PATTERNS[field],
            token,
        )

        if not match:
            return None

        number = match[1]

        # Mood and pain require whole numbers.
        if field != "sleep_hours" and "." in number:
            return clarify

        value = (
            float(number)
            if field == "sleep_hours"
            else int(number)
        )

    else:
        return None

    # Use the same proposal format as Member B.
    return {
        "intent": intent,
        "advice": False,
        "updates": [
            {
                "field": field,
                "value": value,
                "quote": text,
            }
        ],
    }


def hybrid(fallback):
    """Use local extraction first, then the supplied extractor."""

    def extract(topic, text, draft):

        result = try_local(topic, text)

        if result is None:
            return fallback(topic, text, draft)

        return result

    return extract