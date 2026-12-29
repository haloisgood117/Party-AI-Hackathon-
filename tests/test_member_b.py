"""Member B's checks. A stand-in replaces the AI, so they are free and need no key.

They show that our code is right and fits Member A's server. They do not show how
well the real AI reads: for that, run eval.pain and eval.patients.

From the backend folder: python -m unittest discover -s ../tests -v
"""
import json
import os
import unittest
from unittest.mock import patch

from eval.pain import CASES, rule
from eval.patients import PATIENTS, matches, play
from server import extract as b
from server.schemas import Proposal


def update(field, value, quote, start=None, end=None, awake=None):
    return {"field": field, "value": value, "quote": quote, "from": start, "to": end, "awake_minutes": awake}


def answer(*updates, intent="answer", advice=False):
    return {"intent": intent, "advice": advice, "updates": list(updates)}


def one(field, value, quote):
    return answer(update(field, value, quote))


# What a good AI should answer for each reply that reaches it, by (topic, reply).
GOOD_AI = {
    ("mood", "Pretty good today."): one("mood", 4, "Pretty good today."),
    ("mood", "Okay, I guess."): one("mood", 3, "Okay, I guess."),
    ("mood", "Really great!"): one("mood", 5, "Really great!"),
    ("mood", "Low."): one("mood", 2, "Low."),
    ("mood", "Good."): one("mood", 4, "Good."),
    ("mood", "Not great, not terrible."): one("mood", 3, "Not great, not terrible."),
    ("mood", "Good, thanks."): one("mood", 4, "Good, thanks."),
    ("mood", "Okay. Pain’s about a 5 and I slept 6 hours, if that helps."): answer(
        update("mood", 3, "Okay."), update("pain", 5, "Pain's about a 5"), update("sleep_hours", 6, "I slept 6 hours")),
    ("mood", "Pretty good."): one("mood", 4, "Pretty good."),
    ("mood", "A bit low today."): one("mood", 2, "A bit low today."),
    ("mood", "Awful."): one("mood", 1, "Awful."),
    ("pain", "Maybe a 3."): one("pain", 3, "Maybe a 3."),
    ("pain", "It’s bad."): answer(intent="clarify"),
    ("pain", "A 7."): one("pain", 7, "A 7."),
    ("pain", "Zero."): one("pain", 0, "Zero."),
    ("pain", "12."): one("pain", 12, "12."),
    ("pain", "Okay, 9."): one("pain", 9, "Okay, 9."),
    ("pain", "2."): one("pain", 2, "2."),
    ("pain", "Same as yesterday."): answer(intent="clarify"),
    ("pain", "4."): one("pain", 4, "4."),
    ("pain", "It’s a 4. No wait, more like a 6."): one("pain", 6, "more like a 6"),
    ("pain", "1."): one("pain", 1, "1."),
    ("pain", "3."): one("pain", 3, "3."),
    ("pain", "I’d rather not say."): answer(intent="skip"),
    ("sleep_hours", "About seven hours."): one("sleep_hours", 7, "About seven hours."),
    ("sleep_hours", "Barely slept, maybe 4 hours."): one("sleep_hours", 4, "maybe 4 hours"),
    ("sleep_hours", "From 11 to 6:30."): answer(update("sleep_hours", None, "From 11 to 6:30.", "23:00", "06:30", 0)),
    ("sleep_hours", "Five and a half hours."): one("sleep_hours", 5.5, "Five and a half hours."),
    ("sleep_hours", "Eight hours."): one("sleep_hours", 8, "Eight hours."),
    ("sleep_hours", "On and off."): answer(intent="clarify"),
    ("sleep_hours", "About 6 hours."): one("sleep_hours", 6, "About 6 hours."),
    ("sleep_hours", "In bed at 10, up at 6, but awake for an hour in the middle."): answer(
        update("sleep_hours", None, "In bed at 10, up at 6", "22:00", "06:00", 60)),
    ("sleep_hours", "7 and a half."): one("sleep_hours", 7.5, "7 and a half."),
    ("sleep_hours", "7 hours."): one("sleep_hours", 7, "7 hours."),
    ("sleep_hours", "Hardly any. 2 hours."): one("sleep_hours", 2, "2 hours."),
    ("symptoms", "My knee is a bit stiff."): one("symptoms", None, "My knee is a bit stiff."),
    ("symptoms", "My lower back aches."): one("symptoms", None, "My lower back aches."),
    ("symptoms", "No."): answer(intent="nothing_to_report"),
    ("symptoms", "A headache since yesterday."): one("symptoms", None, "A headache since yesterday."),
    ("symptoms", "Just tired. Should I take more of my pills?"): answer(update("symptoms", None, "Just tired."), advice=True),
    ("symptoms", "Nothing new."): one("symptoms", None, "Nothing new."),
    ("symptoms", "Sore shoulder."): one("symptoms", None, "Sore shoulder."),
    ("symptoms", "A rash on my arm. Is it from the new cream?"): answer(update("symptoms", None, "A rash on my arm."), advice=True),
    ("symptoms", "Sick to my stomach."): one("symptoms", None, "Sick to my stomach."),
    ("review", "No, my pain is 5, not 3."): answer(update("pain", 5, "my pain is 5"), intent="correct"),
}


def good_ai(message):
    data = json.loads(message)
    return json.dumps(GOOD_AI[data["topic"], data["reply"]])


def extract_with(model_answer, topic, text):
    """Run extract() as if the AI had given this answer."""
    raw = model_answer if isinstance(model_answer, str) else json.dumps(model_answer)
    with patch.object(b, "ask_gemini", lambda message: raw):
        return b.extract(topic, text, {})


class MemberBTests(unittest.TestCase):
    def test_all_12_patients_through_member_a_server(self):
        with patch.object(b, "ask_gemini", good_ai):
            for patient in PATIENTS:
                with self.subTest(patient["id"]):
                    view, _ = play(patient, b.extract)
                    self.assertTrue(matches(patient["id"], view), view)

    def test_every_answer_fits_member_a_schema(self):
        for (topic, text), model_answer in GOOD_AI.items():
            with self.subTest(text):
                Proposal.model_validate(extract_with(model_answer, topic, text))

    def test_sample_for_handoff(self):
        self.assertEqual(extract_with(one("pain", 9.0, "Okay, 9."), "pain", "Okay, 9."), {
            "intent": "answer", "advice": False, "updates": [{"field": "pain", "value": 9, "quote": "Okay, 9."}]})

    def test_12_is_passed_on_and_not_changed_to_10(self):
        self.assertEqual(extract_with(one("pain", 12, "12."), "pain", "12.")["updates"][0]["value"], 12)

    def test_guesses_and_invented_quotes_are_dropped(self):
        for topic, text, model_answer in [
                ("pain", "It’s bad.", one("pain", 8, "It's bad.")),
                ("pain", "It hurts.", one("pain", 5, "about a 5")),
                ("sleep_hours", "I slept fine.", one("sleep_hours", 8, "I slept fine.")),
                ("sleep_hours", "Went to bed late.", answer(update("sleep_hours", None, "Went to bed late.", "23:00", "06:30"))),
                ("symptoms", "Should I rest?", one("symptoms", None, "Should I rest?"))]:
            with self.subTest(text):
                self.assertEqual(extract_with(model_answer, topic, text), {"intent": "clarify", "advice": False, "updates": []})

    def test_quotes_come_back_in_the_patients_own_characters(self):
        got = extract_with(one("pain", 5, "Pain's about a 5"), "pain", "Pain’s about a 5")
        self.assertEqual(got["updates"][0]["quote"], "Pain’s about a 5")

    def test_broken_answers_are_errors(self):
        for raw in ("not json", "{}", "null", '{"intent":"answer","advice":false,"updates":[{"field":"pain"}]}'):
            with self.subTest(raw), self.assertRaises(b.ExtractError) as caught:
                extract_with(raw, "pain", "3.")
            self.assertEqual(caught.exception.code, "bad_answer")

    def test_missing_key_is_an_error(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}), self.assertRaises(b.ExtractError) as caught:
            b.extract("pain", "3.", {})
        self.assertEqual(caught.exception.code, "no_key")

    def test_the_simple_rule_scores_5_of_10(self):
        self.assertEqual(sum(rule(reply) == right for reply, right in CASES), 5)
