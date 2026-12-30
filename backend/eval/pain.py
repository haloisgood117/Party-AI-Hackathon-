"""Compares the AI with a simple rule on ten extra pain replies (page 9 of the team plan).

    python -m eval.pain        takes about a minute
"""
import re

from server.extract import ExtractError, extract_with_ai

from .common import begin, save, stop_early

CASES = [  # reply, right answer. "Ask" means ask again.
    ("2.", 2),
    ("No pain, zero.", 0),
    ("I first thought 8, but make it 5.", 5),
    ("I slept 6 hours. My pain is 3.", 3),
    ("Please skip this one.", "Skip"),
    ("11.", "Ask"),
    ("Either 4 or 7. I’m unsure.", "Ask"),
    ("0.", 0),
    ("Still sore.", "Ask"),
    ("It was 5 yesterday. Today it’s 4.", 4),
]


def rule(reply):
    """The simple rule: the first number in digits, or Skip."""
    if "skip" in reply.lower():
        return "Skip"
    number = re.search(r"\d+", reply)
    return int(number[0]) if number and int(number[0]) <= 10 else "Ask"


def ai(reply):
    """The AI's first answer, with the same 0 to 10 check the app makes."""
    proposal = extract_with_ai("pain", reply, {})
    if proposal["intent"] == "skip":
        return "Skip"
    pain = next((u["value"] for u in proposal["updates"] if u["field"] == "pain"), None)
    return pain if isinstance(pain, int) and 0 <= pain <= 10 else "Ask"


def main():
    begin()
    print(f"{'REPLY':38}{'RIGHT':8}{'RULE':8}AI")
    results = []
    for reply, right in CASES:
        try:
            got = ai(reply)
        except ExtractError as error:
            if stop_early():
                break
            got = f"error: {error.code}"  # counts as a miss
        results.append({"reply": reply, "right": right, "rule": rule(reply), "ai": got})
        print(f"{reply:38}{right!s:8}{rule(reply)!s:8}{got}{'' if got == right else '   <- miss'}")
    print(f"\nRule: {sum(r['rule'] == r['right'] for r in results)} of {len(results)}")
    print(f"AI:   {sum(r['ai'] == r['right'] for r in results)} of {len(results)}")
    save("pain", results)
    return (f"AI {sum(r['ai'] == r['right'] for r in results)} of {len(results)} on pain replies, "
            f"simple rule {sum(r['rule'] == r['right'] for r in results)} of {len(results)}")


if __name__ == "__main__":
    main()
