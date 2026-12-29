"""Shared by the two live checks. Both use the real AI and cost nothing on Gemini's free plan."""
import hashlib
import json
import time
from pathlib import Path

from server import extract as b

HERE = Path(__file__).parent
SECONDS_BETWEEN_CALLS = 5  # stays inside the free limit
PROMPT_VERSION = hashlib.sha256(b.PROMPT.encode()).hexdigest()[:8]  # changes whenever prompt.txt does


def slow_extract(topic, text, draft):
    time.sleep(SECONDS_BETWEEN_CALLS)
    try:
        return b.extract(topic, text, draft)
    except b.ExtractError as error:
        print(f"The AI call failed: {error.code}")
        raise


def heading():
    print(f"Model: {b.MODEL}   Prompt version: {PROMPT_VERSION}\n")


def save(name, results):
    """Each run gets its own file, so a fix never erases an earlier result."""
    folder = HERE / "results"
    folder.mkdir(exist_ok=True)
    path = folder / f"{name}-{time.strftime('%m%d-%H%M%S')}.json"
    data = {"model": b.MODEL, "prompt_version": PROMPT_VERSION, "results": results}
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    print(f"Saved to {path.relative_to(HERE.parent)}")
