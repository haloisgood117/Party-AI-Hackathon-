"""Member B. Turns one patient reply into proposed data, using AI.

    from server.extract import extract

    extract("pain", "Okay, 9.", {"mood": 2, "pain": None, ...})
    -> {"intent": "answer", "advice": False,
        "updates": [{"field": "pain", "value": 9, "quote": "Okay, 9."}]}

What happens inside:
    1. plain_answer() reads replies such as "7" or "Low." without the AI, to save requests.
    2. ask_gemini() gets the model's reading of everything else.
    3. clean() drops anything the patient did not say, works out sleep from
       times, and returns the exact shape of Proposal in schemas.py.

It only proposes. flow.py checks the ranges and decides what to save, so a pain
of 12 is passed on as 12. If there is no usable answer it raises ExtractError,
and main.py answers 503.
"""
import json
import os
from pathlib import Path

from dotenv import load_dotenv
from google import genai
from google.genai import errors

from .evidence import find_quote, hours_between, hours_were_said, mood_fits, pain_was_said, symptom_is_theirs
from .plain import plain_answer
from .schemas import TOPICS

load_dotenv()  # reads GEMINI_API_KEY from a .env file in backend/ or the repo's main folder

# Google counts free requests separately for each model. If the first is out of
# requests, the next one answers, so the patient doesn't have to wait.
FREE_MODELS = ["gemini-3.5-flash-lite", "gemini-3.1-flash-lite"]
MODEL = os.environ.get("GEMINI_MODEL") or FREE_MODELS[0]
BACKUP_MODELS = [model for model in FREE_MODELS if model != MODEL]
PROMPT = (Path(__file__).parent / "prompt.txt").read_text(encoding="utf-8")
TIMEOUT_SECONDS = 12  # shorter than the 15 seconds main.py waits


def _object(properties):
    return {"type": "object", "properties": properties, "required": list(properties)}


# The exact shape the model has to answer in.
MODEL_ANSWER = _object({
    "danger": {"type": "string", "enum": ["none", "emergency", "self_harm"]},
    "intent": {"type": "string", "enum": ["answer", "nothing_to_report", "clarify", "skip", "correct", "agree"]},
    "advice": {"type": "boolean"},
    "question": {"type": ["string", "null"]},
    "hint": {"type": ["string", "null"]},
    "refers_back": {"type": "string", "enum": ["same", "gone", "no"]},
    "updates": {"type": "array", "items": _object({
        "field": {"type": "string", "enum": list(TOPICS)},
        "value": {"type": ["number", "null"]},
        "quote": {"type": "string"},
        "add": {"type": "boolean"},
        "from": {"type": ["string", "null"]},
        "to": {"type": ["string", "null"]},
        "awake_minutes": {"type": ["number", "null"]},
    })},
})


class ExtractError(Exception):
    """No usable answer. The code says why: no_key, bad_key, bad_model, busy, timeout, unavailable or bad_answer."""

    def __init__(self, code, daily=False):
        super().__init__(code)
        self.code = code
        self.daily = daily  # with "busy": True if the whole day's requests are used up


def extract(topic, text, draft):
    """topic is mood, pain, sleep_hours, symptoms or review. draft is the record so far."""
    return plain_answer(topic, text, draft.get("last_symptoms")) or extract_with_ai(topic, text, draft)


def extract_with_ai(topic, text, draft):
    """Always asks the AI. The accuracy checks in eval/ use this."""
    message = json.dumps({"topic": topic, "recorded_symptoms": draft.get("symptoms"),
                          "last_time_symptoms": draft.get("last_symptoms"), "reply": text}, ensure_ascii=False)
    answer = ask_gemini(message)
    try:
        return clean(json.loads(answer), topic, text)
    except (ValueError, KeyError, TypeError, AttributeError):
        raise ExtractError("bad_answer") from None


def clean(answer, topic, text):
    if answer["danger"] != "none":
        # flow.py stops the chat with its own fixed message.
        return {"intent": "answer", "advice": False, "updates": [], "danger": answer["danger"]}

    intent = answer["intent"]
    if intent == "nothing_to_report":
        intent = "none"

    updates = {}
    for item in answer["updates"]:
        field, quote = item["field"], find_quote(text, item["quote"])
        value = supported_value(item, quote, text)
        if value is not None and field in TOPICS:
            # The interval calculation used the whole reply, including time awake.
            # Keep it only after the quote and the proposed times passed validation.
            if field == "sleep_hours" and item.get("from") and item.get("to"):
                quote = text.strip()
            updates[field] = {"field": field, "value": value, "quote": quote}
            if field == "symptoms" and item["add"]:
                updates[field]["add"] = True

    if intent == "answer" and not updates:
        intent = "clarify"  # nothing it said could be traced to the reply
    proposal = {"intent": intent, "advice": answer["advice"], "updates": list(updates.values())}
    hint = find_quote(text, answer.get("hint") or "")
    if hint and "symptoms" not in updates:
        proposal["hint"] = hint
    question = find_quote(text, answer.get("question") or "")
    if question and answer["advice"]:
        proposal["question"] = question
    if answer.get("refers_back") in ("same", "gone"):
        proposal["refers_back"] = answer["refers_back"]
    return proposal


def supported_value(item, quote, text):
    """The value, or None if the patient's words don't support it. evidence.py explains each check."""
    field, value = item["field"], item["value"]
    if quote is None:
        return None
    if field == "symptoms":
        return quote if "?" not in quote and symptom_is_theirs(text, quote) else None

    if field == "sleep_hours" and item.get("from") and item.get("to"):
        value = hours_between(item["from"], item["to"], item.get("awake_minutes"), text)
    elif value is None:
        return None
    elif field == "sleep_hours" and not hours_were_said(value, quote, text):
        return None
    elif field == "pain" and not pain_was_said(value, quote, text):
        return None
    elif field == "mood" and not mood_fits(value, quote):
        return None

    if value is None:
        return None
    value = round(value, 2)
    return int(value) if value == int(value) else value


def ask_gemini(message):
    """Ask the main model, or a backup if the main one is out of requests."""
    for model in [MODEL, *BACKUP_MODELS]:
        try:
            return call_model(model, message)
        except ExtractError as error:
            if error.code != "busy":
                raise
            out_of_requests = error
    raise out_of_requests


def call_model(model, message):
    """The only function that talks to Gemini. One call is one request."""
    key = os.environ.get("GEMINI_API_KEY")
    if not key:
        raise ExtractError("no_key")
    client = genai.Client(api_key=key, http_options={"timeout": TIMEOUT_SECONDS * 1000})
    try:
        response = client.models.generate_content(
            model=model,
            contents=message,
            config={
                "system_instruction": PROMPT,
                "response_mime_type": "application/json",
                "response_json_schema": MODEL_ANSWER,
                "max_output_tokens": 4000,
            },
        )
    except Exception as error:  # the network and the AI service fail in many ways
        code = _error_code(error)
        daily = code == "busy" and "PerDay" in str(error)
        # Never print the error itself or the patient's words.
        print(f"AI error: {code} ({type(error).__name__}) {model}{', daily limit reached' if daily else ''}")
        raise ExtractError(code, daily) from None
    if not response.candidates or response.candidates[0].finish_reason != "STOP":
        raise ExtractError("bad_answer")  # cut short or blocked
    return response.text


def _error_code(error):
    if isinstance(error, errors.APIError):
        if error.code == 429:
            return "busy"
        if error.code in (401, 403) or "API key" in str(error.message):
            return "bad_key"
        if error.code == 404:
            return "bad_model"
    elif "Timeout" in type(error).__name__:
        return "timeout"
    return "unavailable"
