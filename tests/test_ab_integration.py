"""Offline checks across A's session logic and B's extraction & history."""
import json
from pathlib import Path
from tempfile import TemporaryDirectory
import unittest
from unittest.mock import patch

from fastapi.testclient import TestClient

from server import extract, history
from server.main import create_app
from server.safety import STOP, SELF_HARM_STOP


def reply(*updates, **extra):
    return json.dumps({
        "intent": "answer", "advice": False, "danger": "none",
        "updates": [{"field": name, "value": value, "quote": quote, "add": False}
                    for name, value, quote in updates],
        **extra,
    })


class IntegratedCheckIn(unittest.TestCase):
    def setUp(self):
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        memory = patch.object(history, "FILE", Path(folder.name) / "history.db")
        memory.start()
        self.addCleanup(memory.stop)
        provider = patch.object(extract, "ask_gemini", side_effect=AssertionError("Unexpected call"))
        self.model = provider.start()
        self.addCleanup(provider.stop)
        self.client = TestClient(create_app())
        self.addCleanup(self.client.close)
        self.start()

    def start(self, patient=None):
        self.view = self.client.post("/api/start", json={"patient": patient}).json()

    def send(self, text, status=200, **args):
        body = dict(session_id=self.view["session_id"], revision=self.view["revision"],
                    text=text, **args)
        r = self.client.post("/api/turn", json=body)
        self.assertEqual(r.status_code, status, r.text)
        if status == 200:
            self.view = r.json()
        return r

    def sequence(self, *texts):
        for text in texts:
            self.send(text)

    def test_review_quotes_record_and_history(self):
        self.start("1042")
        self.sequence("Good", "5", "6.5 hours", "Skip", "pain 9", "pain 3", "sleep 8")
        self.assertEqual(self.view["evidence"], {"mood": "Good", "pain": "pain 3", "sleep_hours": "sleep 8"})
        self.assertEqual([(c["before"], c["after"]) for c in self.view["corrections"]],
                         [(5, 9), (9, 3), (6.5, 8)])
        self.assertIsNone(history.last("1042"))
        self.sequence("pain 15", "3", "Yes")
        self.assertEqual(len(self.view["corrections"]), 3)
        self.assertEqual(self.view["record"], dict(mood=4, pain=3, sleep_hours=8,
                                                   symptoms=None, confirmed="Yes"))
        self.assertEqual(history.last("1042")[1], self.view["record"])
        self.assertIsNone(history.last("2077"))
        self.model.assert_not_called()

    def test_local_word_answers_and_explicit_edit(self):
        self.sequence("Okay", "Zero.", "Eight hours.", "No symptoms", "pain 0", "Yes")
        self.assertEqual(self.view["record"]["pain"], 0)
        self.assertEqual(self.view["record"]["sleep_hours"], 8)
        self.assertEqual(self.view["corrections"], [])
        self.model.assert_not_called()

    def test_complex_turn_once_then_invalid_edit(self):
        self.send("Good")
        self.model.side_effect = [reply(("pain", 9, "9"))]
        self.sequence("My pain is not 8 but 9", "5", "skip", "pain 12")
        self.assertEqual(self.view["draft"]["pain"], 9)
        self.assertEqual(self.view["evidence"]["pain"], "9")
        self.assertEqual(self.view["corrections"], [])
        self.model.assert_called_once()

    def test_early_symptom_kept_on_skip_then_cleared_by_edit(self):
        self.model.side_effect = [reply(("mood", 2, "Low"), ("symptoms", None, "stiff knee"))]
        self.sequence("Low, stiff knee", "0", "7", "skip")
        self.assertEqual(self.view["evidence"]["symptoms"], "stiff knee")
        self.send("", action="edit", field="symptoms")
        self.send("No.")
        self.assertNotIn("symptoms", self.view["evidence"])
        self.assertIsNone(self.view["draft"]["symptoms"])
        self.assertEqual(self.view["corrections"][0]["previous_quote"], "stiff knee")

    def test_returning_patient_quotes_today(self):
        self.start("1042")
        self.model.side_effect = [reply(("symptoms", None, "My knee hurts.")),
                                  reply(refers_back="same", intent="clarify")]
        self.sequence("Good", "2", "7", "My knee hurts.", "Yes")
        self.start("1042")
        self.sequence("Skip", "Same as last time.")
        self.assertIsNone(self.view["draft"]["pain"])
        self.sequence("Yes.", "Skip", "Yes.")
        self.assertEqual(self.view["draft"]["symptoms"], "My knee hurts.")
        self.assertEqual(self.view["draft"]["pain"], 2)
        self.assertEqual(self.view["evidence"], {"pain": "Yes.", "symptoms": "Yes."})
        self.assertIsNone(self.view["record"])
        self.assertEqual(self.model.call_count, 2)

    def test_error_then_local_retry_preserves_earlier_evidence(self):
        self.sequence("Good", "2")
        self.model.side_effect = extract.ExtractError("busy")
        with self.assertLogs("uvicorn.error", level="WARNING") as logs:
            r = self.send("an uncertain duration", status=503)
        self.assertIn("reason=extractor_busy", logs.output[0])
        self.assertIn(r.headers["X-Request-ID"], logs.output[0])
        self.send("6.5 hours")
        self.assertEqual(self.view["evidence"], {"mood": "Good", "pain": "2", "sleep_hours": "6.5 hours"})
        self.model.assert_called_once()

    def test_stop_clears_session_without_saving(self):
        self.start("1042")
        self.sequence("Good", "1", "7", "skip", "pain 9", "No chest pain today")
        self.assertEqual(self.view["message"], STOP)
        self.assertEqual(self.view["evidence"], {})
        self.assertEqual(self.view["corrections"], [])
        self.assertIsNone(history.last("1042"))
        self.send("Yes.", status=409)
        self.model.assert_not_called()

    def test_both_model_stop_types_clear_questions_and_evidence(self):
        for danger, message in [("emergency", STOP), ("self_harm", SELF_HARM_STOP)]:
            with self.subTest(danger=danger):
                self.start()
                self.model.side_effect = [
                    reply(("symptoms", None, "A rash."), advice=True, question="What caused it?"),
                    reply(danger=danger),
                ]
                self.sequence("Good", "3", "8", "A rash. What caused it?", "pain 2")
                self.assertEqual(self.view["questions"], ["What caused it?"])
                self.assertEqual(self.view["evidence"]["symptoms"], "A rash.")
                self.send("Fictional model flag")
                self.assertEqual(self.view["message"], message)
                self.assertEqual(self.view["state"], "stopped")
                self.assertEqual(self.view["questions"], [])
                self.assertEqual(self.view["evidence"], {})
                self.assertEqual(self.view["corrections"], [])
                self.assertIsNone(self.view["record"])
