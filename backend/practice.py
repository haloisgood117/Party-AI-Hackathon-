"""Optional local exercise. Keep outside the team repo. No AI runs here.

Run: python -m uvicorn practice:app --host 127.0.0.1 --port 8000
Use numeric input or a mood label. This never imports Member B's module.
"""
import re

from server.main import create_app
from server.safety import advice_question


def practice_extract(topic, text, draft):
    data = {"intent": "clarify", "advice": advice_question(text), "updates": []}
    if data["advice"]:
        return data
    quote = text.strip()
    words = quote.casefold().rstrip(".!")
    labels = ["very low", "low", "okay", "good", "very good"]
    if topic == "mood" and words in labels:
        value = labels.index(words) + 1
    elif topic in ("mood", "pain", "sleep_hours") and re.fullmatch(r"-?\d+(?:\.\d+)?", words):
        value = float(words) if "." in words else int(words)
    elif topic == "symptoms" and "?" not in text:
        value = quote
    else:
        return data
    data["intent"] = "answer"
    data["updates"].append({"field": topic, "value": value, "quote": quote})
    return data


app = create_app(practice_extract, practice=True)
