"""Member B. Reads answers that need no interpreting, so they don't use an AI request.

Only a whole reply that can mean one thing counts, such as "7", "Zero." or "Low."
Anything longer goes to the AI: it may hold a second answer, a question for the
care team, or an emergency.
"""
import re

from .evidence import NUMBER_WORDS

MOODS = {"very low": 1, "low": 2, "okay": 3, "ok": 3, "good": 4, "very good": 5}
NO_SYMPTOMS = {"no", "nope", "none", "no symptoms", "nothing"}
STILL = {"yes", "yep", "yeah", "still", "yes still", "yes, still", "it is", "yes it is", "yes, it is", "same", "the same"}
NUMBER = r"(\d+(?:\.\d+)?|" + "|".join(NUMBER_WORDS) + ")"


def plain_answer(topic, text, last_symptoms=None):
    """The same shape as extract(), or None if the AI should read this reply."""
    quote = text.strip()
    words = " ".join(quote.lower().rstrip(".! ").split())
    value = None

    if topic == "symptoms" and words in NO_SYMPTOMS:
        return {"intent": "none", "advice": False, "updates": []}
    if topic == "symptoms" and last_symptoms and words in STILL:
        return {"intent": "answer", "advice": False, "updates": [], "refers_back": "same"}
    if topic == "mood":
        value = MOODS.get(words)
    if topic == "pain":
        value = _number(re.fullmatch(NUMBER + r"(?: ?/ ?10| out of (?:10|ten))?", words))
    if topic == "sleep_hours":
        value = _number(re.fullmatch(NUMBER + r"(?: ?(?:h|hrs?|hours?))?", words))

    if value is None:
        return None
    return {"intent": "answer", "advice": False, "updates": [{"field": topic, "value": value, "quote": quote}]}


def _number(match):
    if not match:
        return None
    word = match[1]
    value = NUMBER_WORDS.index(word) if word in NUMBER_WORDS else float(word)
    return int(value) if value == int(value) else value
