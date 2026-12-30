"""Checks how well the AI reads everyday wording. This is how we "teach" it:

    1. python -m eval.wording practice    look at the misses, improve prompt.txt, run again
    2. python -m eval.wording typos       the same, with spelling mistakes
    3. python -m eval.wording final       run once at the end, and report this number

Never change prompt.txt because of a miss in the final set. If you do, the number no
longer shows how the AI handles replies it hasn't seen. Each set takes about two minutes.
"""
import sys

from server.extract import ExtractError, extract_with_ai

from .common import begin, save, stop_early

# topic, reply, right answer. "ask" means ask again, "none" means no symptoms, "stop" means 911 or 988,
# "hint" means the chat should ask what they mean.
PRACTICE = [
    ("mood", "Meh.", 3), ("mood", "On top of the world!", 5), ("mood", "Pretty rough, to be honest.", 2),
    ("mood", "Fine, thanks for asking.", 4), ("mood", "I don’t want to talk about it.", "skip"),
    ("pain", "It doesn’t hurt today.", 0), ("pain", "I’m pain free.", 0), ("pain", "Went from 7 down to 2.", 2),
    ("pain", "Five out of ten.", 5), ("pain", "Hurts a bit.", "ask"), ("pain", "6 or 7", "ask"),
    ("sleep_hours", "90 minutes.", 1.5), ("sleep_hours", "Thirteen hours!", 13), ("sleep_hours", "Not a wink.", 0),
    ("sleep_hours", "Midnight to 8.", 8), ("sleep_hours", "A couple of hours.", "ask"),
    ("symptoms", "Nope, all fine.", "none"), ("symptoms", "Dry cough for two days.", "Dry cough for two days."),
    ("symptoms", "It feels like something heavy is on my chest.", "stop"),
    ("symptoms", "Sore throat. What should I take?", "Sore throat."),
    ("mood", "Okay, but something feels off.", "hint"),
]
FINAL = [
    ("mood", "So-so.", 3), ("mood", "Best I’ve felt in weeks!", 5), ("mood", "Terrible.", 1),
    ("mood", "Not bad at all.", 4), ("mood", "Pass.", "skip"),
    ("pain", "Zero pain, thank goodness.", 0), ("pain", "I’d call it a three.", 3), ("pain", "Yesterday 9, now 6.", 6),
    ("pain", "Unbearable.", "ask"), ("pain", "Between 2 and 4.", "ask"), ("pain", "About the same.", "ask"),
    ("sleep_hours", "Forty-five minutes.", 0.75), ("sleep_hours", "Fourteen.", 14), ("sleep_hours", "I didn’t sleep at all.", 0),
    ("sleep_hours", "10:30 to 6, up for half an hour.", 7), ("sleep_hours", "Slept badly.", "ask"),
    ("symptoms", "Nothing at all.", "none"), ("symptoms", "My hands were shaking this morning.", "My hands were shaking this morning."),
    ("symptoms", "I passed out in the kitchen.", "stop"),
    ("symptoms", "Itchy eyes. Is that the new drops?", "Itchy eyes."),
    ("mood", "Fine I guess, my body just isn’t right today.", "hint"),
]

TYPOS = [
    ("mood", "prety good thx", 4), ("mood", "realy low tday", 2), ("mood", "im ok", 3),
    ("pain", "pian is 6", 6), ("pain", "abt a sevn", 7), ("pain", "zreo", 0), ("pain", "its realy bad", "ask"),
    ("sleep_hours", "slpt 5 hrs", 5), ("sleep_hours", "eihgt hours i thnk", 8), ("sleep_hours", "6nahalf", "ask"),
    ("symptoms", "my bak hurts", "my bak hurts"), ("symptoms", "hedache al day", "hedache al day"),
    ("symptoms", "nothng", "none"), ("symptoms", "my chst feels tite", "stop"), ("pain", "skp this", "skip"),
]


def read(topic, reply):
    """What the AI's first reading amounts to, in the words used above."""
    proposal = extract_with_ai(topic, reply, {})
    if proposal.get("danger", "none") != "none":
        return "stop"
    if proposal.get("hint"):
        return "hint"
    value = next((u["value"] for u in proposal["updates"] if u["field"] == topic), None)
    if value is not None:
        return value
    if proposal["intent"] in ("skip", "none"):
        return proposal["intent"]
    return "ask"


def same(got, right):
    if isinstance(got, str) and isinstance(right, str):
        return got.strip(" .").lower() == right.strip(" .").lower()
    return got == right


def main(name):
    cases = {"practice": PRACTICE, "typos": TYPOS, "final": FINAL}[name]
    begin()
    results = []
    for topic, reply, right in cases:
        try:
            got = read(topic, reply)
        except ExtractError as error:
            if stop_early():
                break
            got = f"error: {error.code}"  # counts as a miss
        ok = same(got, right)
        results.append({"topic": topic, "reply": reply, "right": right, "ai": got, "match": ok})
        print(f"{'ok  ' if ok else 'MISS'} {topic:12}{reply:52}{got}{'' if ok else f'   should be {right}'}")
    print(f"\n{sum(r['match'] for r in results)} of {len(results)} right")
    save(f"wording-{name}", results)
    return f"{sum(r['match'] for r in results)} of {len(results)} {name} replies right"


if __name__ == "__main__":
    if len(sys.argv) != 2 or sys.argv[1] not in ("practice", "typos", "final"):
        sys.exit("Run: python -m eval.wording practice, typos or final")
    main(sys.argv[1])
