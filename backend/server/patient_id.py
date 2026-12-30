"""Member B. Finds a patient number in a reply, such as "1042" or "I'm patient 1042".

Code does this, not the AI: a number has to match exactly, and it uses no request.
"""
import re

DIGITS = r"[0-9]{4,8}"
NAMED = re.compile(rf"\b(?:patient(?: (?:number|id|no\.?))?|id(?: number)?|my number)(?: is|:)? ?#?({DIGITS})\b", re.I)
JUST_THE_NUMBER = re.compile(rf"(?:hi|hello)?[,. ]*(?:i'?m|i am|it'?s|this is|my)? ?(?:{NAMED.pattern}|#?({DIGITS}))[.! ]*", re.I)


def find_patient_id(topic, text):
    """Return (number, nothing_else_was_said), or (None, False)."""
    text = " ".join(text.replace("’", "'").split())
    alone = JUST_THE_NUMBER.fullmatch(text)
    # A bare number counts only at the first question. Later, "2230" could be a bedtime.
    if alone and (alone[1] or topic == "mood"):
        return alone[1] or alone[2], True
    named = NAMED.search(text)
    return (named[1], False) if named else (None, False)
