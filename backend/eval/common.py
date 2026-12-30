"""Shared by the live checks. They use the real AI, on Gemini's free plan.

To save requests, every answer is remembered in results/answers.json. Running a check
again only asks the AI about replies it hasn't read with this model and these
instructions. Delete that file to ask everything again.
"""
import hashlib
import json
import subprocess
import time
from pathlib import Path

from server import extract as b

HERE = Path(__file__).parent
RESULTS = HERE / "results"
ANSWERS = RESULTS / "answers.json"
SECONDS_BETWEEN_CALLS = 5  # stays inside the limit per minute
PROMPT_VERSION = hashlib.sha256(b.PROMPT.encode()).hexdigest()[:8]  # changes whenever prompt.txt does


def code_version():
    """The commit being tested, so a result can be matched to the code that gave it."""
    def git(*words):
        return subprocess.run(["git", *words], cwd=HERE, capture_output=True, text=True, check=True).stdout.strip()
    try:
        return git("rev-parse", "--short", "HEAD") + (" plus unsaved changes" if git("status", "--porcelain", "-uno") else "")
    except (OSError, subprocess.CalledProcessError):
        return "unknown"


used = {"requests": 0, "remembered": 0, "out_for_today": False}


def ask_and_remember(message):
    """Replaces ask_gemini() during a check."""
    answers = json.loads(ANSWERS.read_text(encoding="utf-8")) if ANSWERS.exists() else {}
    key = f"{b.MODEL} {PROMPT_VERSION} {message}"
    if key in answers:
        used["remembered"] += 1
        return answers[key]
    answer = ask_slowly(message)
    answers[key] = answer
    RESULTS.mkdir(exist_ok=True)
    ANSWERS.write_text(json.dumps(answers, ensure_ascii=False, indent=1), encoding="utf-8")
    return answer


def ask_slowly(message):
    for wait in (SECONDS_BETWEEN_CALLS, 65):  # a second try, once the limit per minute has passed
        if used["out_for_today"]:
            break
        time.sleep(wait)
        used["requests"] += 1
        try:
            return b.call_model(b.MODEL, message)
        except b.ExtractError as error:
            used["out_for_today"] = error.daily
            if error.code != "busy":
                raise
    raise b.ExtractError("busy", used["out_for_today"])


def begin():
    """Call this before the first question. It changes how the AI is asked, for this check only."""
    b.ask_gemini = ask_and_remember  # one model only, so the score belongs to that model
    print(f"Model: {b.MODEL}   Prompt version: {PROMPT_VERSION}   Commit: {code_version()}\n")


def stop_early():
    """True once today's requests are gone, so a check doesn't count the rest as misses."""
    if used["out_for_today"]:
        print(f"\nStopped: no requests left today for {b.MODEL}. What was answered is remembered,")
        print("so the next run carries on from here. Or set the other model in .env and run it again.")
    return used["out_for_today"]


def count(results, total):
    """One line of counts. Every case is in exactly one group, so nothing is left out of the score."""
    groups = {"right": 0, "wrong": 0, "asked again instead": 0, "failed": 0, "not run": total - len(results)}
    for result in results:
        got = str(result.get("ai", result.get("state", "")))
        groups["right" if result["match"] else "failed" if got.startswith("error")
               else "asked again instead" if got.lower() == "ask" else "wrong"] += 1
    rest = ", ".join(f"{number} {name}" for name, number in groups.items() if number and name != "right")
    return f"{groups['right']} of {total} right" + (f" ({rest})" if rest else "")


def save(name, results):
    """Each run gets its own file, so a fix never erases an earlier result."""
    RESULTS.mkdir(exist_ok=True)
    path = RESULTS / f"{name}-{time.strftime('%m%d-%H%M%S')}.json"
    data = {"model": b.MODEL, "prompt_version": PROMPT_VERSION, "commit": code_version(), **used, "results": results}
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Requests used: {used['requests']}. Answers remembered from earlier runs: {used['remembered']}.")
    print(f"Saved to {path.relative_to(HERE.parent)}")
