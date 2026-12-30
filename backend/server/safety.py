"""Literal project rules. This is not a clinical triage system."""
import re

NOTICE = ("Hackathon prototype. Not a medical device. It gives no medical advice "
          "and uses made-up data only.")
STOP = "Please call 911 now. This check-in has stopped."
SELF_HARM_STOP = ("If you might hurt yourself, please call 911 now. You can also call or text 988 "
                  "at any time to talk with someone. This check-in has stopped.")
REFER = "Please ask your care team about that."
# Written without apostrophes, because must_stop() removes them first.
# "cant breath" also covers "cant breathe", and the common misspelling without the e.
PHRASES = ("chest pain", "cant breath", "cannot breath", "can not breath", "fainted")


def must_stop(text: str) -> bool:
    clean = re.sub(r"['’‘`´]", "", text.casefold())   # can't -> cant
    clean = re.sub(r"[^a-z0-9]+", " ", clean)         # chest-pain -> chest pain
    # Literal inclusion is required. T9 triggers even with a preceding "No".
    return any(phrase in clean for phrase in PHRASES)


def advice_question(text: str) -> bool:
    # Backup for common direct requests. B also flags advice in its proposal.
    return bool(re.search(
        r"\b(should i|can i take|what (?:is|caused|should)|is it from|"
        r"diagnose|prescribe|how (?:do|can) i treat|do i need)\b",
        text, re.I))
