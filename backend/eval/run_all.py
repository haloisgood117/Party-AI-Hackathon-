"""The live evaluation. Checks that the AI answers, runs every check, and writes one summary.

    python -m eval.run_all      up to 121 requests, about 12 minutes

If the day's requests run out it stops, and the next run carries on from there. The
"final" wording set is left out on purpose. Run it once, after the last change to prompt.txt:

    python -m eval.wording final
"""
import json
import sys
import time

from server import extract as b

from . import common, emergencies, pain, patients, wording

CHECKS = [
    ("The 12 workbook patients", lambda: patients.main([])),
    ("Emergencies in other words", emergencies.main),
    ("The AI against a simple rule", pain.main),
    ("Spelling mistakes", lambda: wording.main("typos")),
    ("Everyday wording", lambda: wording.main("practice")),
]
HELP = {
    "no_key": "Add GEMINI_API_KEY to the .env file in the main folder.",
    "bad_key": "Google refused the key. Copy it again into .env.",
    "bad_model": "This model isn't available to you. Set the other one with GEMINI_MODEL in .env.",
    "busy": "No requests left. Wait until midnight Pacific time, or set the other model with GEMINI_MODEL in .env.",
}


def ready():
    """One request, so a wrong key or model shows up now and not halfway through."""
    common.begin()
    try:
        proposal = b.extract_with_ai("pain", "I would call it a four.", {})
    except b.ExtractError as error:
        print(f"Not ready: {error.code}. {HELP.get(error.code, 'Check your internet connection and try again.')}")
        return False
    print("Ready. The AI read a test reply as", json.dumps(proposal["updates"]))
    return True


def main():
    if not ready():
        sys.exit(1)
    lines = []
    for title, check in CHECKS:
        print(f"\n=== {title} ===")
        lines.append(f"- {title}: {check()}")
        if common.used["out_for_today"]:
            lines.append("- Stopped early: the day's requests ran out. Run it again to carry on.")
            break
    summary = "\n".join([f"# Live results, {time.strftime('%B %d, %Y')}", "",
                         f"Model {b.MODEL}, instructions version {common.PROMPT_VERSION}.", "", *lines, ""])
    path = common.RESULTS / "summary.md"
    path.write_text(summary, encoding="utf-8")
    print(f"\n{summary}\nSaved to {path.relative_to(common.HERE.parent)}")


if __name__ == "__main__":
    main()
