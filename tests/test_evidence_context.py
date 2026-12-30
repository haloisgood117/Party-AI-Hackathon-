"""Check model proposals against short and mixed-topic quotes, entirely offline."""
import json
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from server import extract
from server.main import create_app


class EvidenceContextTests(unittest.TestCase):
    def check_turn(self, field, text, quote, value, expected):
        proposal = {"intent": "answer", "advice": False, "danger": "none", "updates": [
            {"field": field, "value": value, "quote": quote, "add": False}
        ]}
        with patch.object(extract, "ask_gemini", return_value=json.dumps(proposal)) as model, \
                TestClient(create_app()) as client:
            view = client.post("/api/start", json={}).json()
            setup = ["Good"] if field == "pain" else ["Good", "0"]
            for reply in [*setup, text]:
                result = client.post("/api/turn", json={
                    "session_id": view["session_id"], "revision": view["revision"], "text": reply,
                })
                self.assertEqual(result.status_code, 200)
                view = result.json()
            model.assert_called_once()
            self.assertEqual(view["draft"][field], expected)
            if expected is None:
                self.assertEqual(view["topic"], field)
                self.assertNotIn(field, view["evidence"])
            else:
                self.assertEqual(view["evidence"][field], quote)

    def test_short_quote_cannot_hide_the_unit_or_scale(self):
        reply = "I slept 6 hours. My pain is 3."
        for text, quote, value in [
            (reply, "6", 6), (reply, "I slept 6", 6),
            ("I slept six hours.", "six", 6),
            ("My pain is 3/10.", "3/10", 10),
            ("My pain is three out of ten.", "ten", 10),
        ]:
            with self.subTest(text=text, quote=quote):
                self.check_turn("pain", text, quote, value, None)

    def test_sleep_cannot_take_a_pain_score_or_part_of_a_duration(self):
        reply = "I slept 6 hours. My pain is 3."
        for text, quote, value in [
            (reply, reply, 3), (reply, "3", 3),
            ("Five and a half hours.", "Five", 5),
            ("I slept 7.5 hours.", "7", 7),
            ("I slept 7 hours 30 minutes.", "7 hours", 7),
            ("About seven hours.", "seven hours", 7.01),
        ]:
            with self.subTest(text=text, quote=quote):
                self.check_turn("sleep_hours", text, quote, value, None)

    def test_valid_short_quotes_and_durations_still_work(self):
        reply = "I slept 6 hours. My pain is 3."
        for field, text, quote, value in [
            ("pain", reply, "3", 3), ("sleep_hours", reply, "6", 6),
            ("pain", "My pain is 3/10.", "3/10", 3),
            ("pain", "My pain is three out of ten.", "three", 3),
            ("sleep_hours", "I slept 7 hours 30 minutes.", "7 hours 30 minutes", 7.5),
            ("sleep_hours", "Only 20 minutes.", "20 minutes", 0.33),
            ("sleep_hours", "Five and a half hours.", "Five and a half hours.", 5.5),
        ]:
            with self.subTest(text=text, quote=quote):
                self.check_turn(field, text, quote, value, value)
