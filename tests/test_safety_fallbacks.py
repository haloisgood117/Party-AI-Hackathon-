"""Offline regression tests for the order of check-in safety checks."""
import unittest
from unittest.mock import Mock

from fastapi.testclient import TestClient

from server.hybrid import hybrid
from server.main import create_app
from server.safety import REFER, STOP


class SafetyFallbackTests(unittest.TestCase):
    def setUp(self):
        self.model = Mock(side_effect=TimeoutError())
        self.client = TestClient(create_app(hybrid(self.model)))
        self.addCleanup(self.client.close)

    def start(self):
        self.view = self.client.post("/api/start").json()

    def turn(self, text, status=200, **options):
        request = dict(session_id=self.view["session_id"],
                       revision=self.view["revision"], text=text)
        response = self.client.post("/api/turn", json={**request, **options})
        self.assertEqual(response.status_code, status)
        if status == 200:
            self.view = response.json()
        return response

    def test_long_stop_wins_over_length_and_stale_revision(self):
        for phrase in ("I fainted.", "I have chest pain.", "I can’t breathe."):
            for text in (phrase.ljust(1001), phrase.rjust(1001)):
                with self.subTest(phrase=phrase, position=text.index(phrase)):
                    self.start()
                    self.turn("Good")
                    self.turn(text, revision=0)
                    self.assertEqual(self.view["state"], "stopped")
                    self.assertEqual(self.view["message"], STOP)
                    self.assertFalse(self.view["evidence"])
                    self.assertIsNone(self.view["draft"]["mood"])
                    self.assertIsNone(self.view["record"])
                    self.turn("Yes", status=409)
        self.start()
        self.turn("a" * 1001, status=422)
        self.turn("Good")  # Same revision is still valid.
        self.assertEqual(self.view["topic"], "pain")
        self.model.assert_not_called()

    def test_advice_on_extraction_failure_keeps_retry_available(self):
        for text in ("Just tired. Should I take more of my pills?",
                     "A rash on my arm. Is it from the new cream?"):
            with self.subTest(text=text):
                self.start()
                for reply in ("Good", "2", "7"):
                    self.turn(reply)
                with self.assertLogs("uvicorn.error", level="WARNING") as logs:
                    failed = self.turn(text, status=503)
                self.assertIn(REFER, failed.json()["detail"])
                self.assertIn("Retry or skip", failed.json()["detail"])
                self.assertIn(failed.headers["X-Request-ID"], logs.output[0])
                self.assertNotIn(text, failed.text + str(logs.output))
                self.turn("No symptoms")
                self.assertEqual(self.view["state"], "review")
                self.assertEqual(self.view["draft"]["pain"], 2)
                self.assertIsNone(self.view["record"])
