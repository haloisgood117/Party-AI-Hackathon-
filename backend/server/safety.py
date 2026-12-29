"""Literal project rules. This is not a clinical triage system."""
import re

NOTICE = ("Hackathon prototype. Not a medical device. It gives no medical advice "
          "and uses made-up data only.")
STOP = "Please call 911 now. This check-in has stopped."
REFER = "Please ask your care team about that."
PHRASES = ("chest pain", "can't breathe", "cant breathe", "fainted")


def must_stop(text: str) -> bool:
    clean = text.casefold().replace("’", "'").replace("‘", "'")
    clean = " ".join(clean.split())
    # Literal inclusion is required. T9 triggers even with a preceding "No".
    return any(phrase in clean for phrase in PHRASES)


def advice_question(text: str) -> bool:
    # Backup for common direct requests. B also flags advice in its proposal.
    return bool(re.search(
        r"\b(should i|can i take|what (?:is|caused|should)|is it from|"
        r"diagnose|prescribe|how (?:do|can) i treat|do i need)\b",
        text, re.I))
