"""Combine local answers and review edits with a single provider fallback."""
import re

from .plain import MOODS, plain_answer

NUMBER = r"[+-]?[0-9]{1,3}(?:\.[0-9]{1,2})?"
PATTERNS = {
    "mood": rf"({NUMBER})",
    "pain": rf"(?:pain\s+)?({NUMBER})(?:\s*/\s*10)?",
    "sleep_hours": rf"({NUMBER})(?:\s*(?:h|hr|hrs|hour|hours))?",
}


def try_local(topic, text, last_symptoms=None):
    """Match the whole input. Session.apply still checks the allowed ranges."""
    token = re.sub(r"[.!]$", "", text.strip().casefold()).strip()
    field, intent = topic, "answer"
    clarify = {"intent": "clarify", "advice": False, "updates": []}

    if topic == "review":
        if re.fullmatch(NUMBER, token):
            return clarify
        edit = re.fullmatch(r"(pain|mood|sleep)\s+(.+)", token)
        if not edit:
            return None
        field, token = edit.groups()
        if field == "sleep":
            field = "sleep_hours"
        intent = "correct"

    if field == "mood" and token in MOODS:
        value = MOODS[token]
    elif field in PATTERNS and (match := re.fullmatch(PATTERNS[field], token)):
        number = match[1]
        if field != "sleep_hours" and "." in number:
            return clarify
        value = float(number) if field == "sleep_hours" else int(number)
    else:
        # B also handles number words, "no symptoms" and historical follow-ups.
        # An unsupported edit must go to the fallback with its full text intact.
        if topic == "review":
            return None
        try:
            return plain_answer(topic, text, last_symptoms)
        except (OverflowError, ValueError):
            return clarify

    return {"intent": intent, "advice": False,
            "updates": [{"field": field, "value": value, "quote": text}]}


def hybrid(fallback):
    """Use one local decision path, then call the supplied fallback at most once."""
    def extract(topic, text, draft):
        result = try_local(topic, text, draft.get("last_symptoms"))
        if result is None:
            return fallback(topic, text, draft)
        return result
    return extract
