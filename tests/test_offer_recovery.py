"""Regression tests for a returning patient's unconfirmed offer. No Gemini calls."""
import unittest
from unittest.mock import Mock, patch

from fastapi.testclient import TestClient

from server import history
from server.hybrid import hybrid
from server.main import create_app


class OfferRecovery(unittest.TestCase):
    def setUp(self):
        old = dict(mood=3, pain=4, sleep_hours=7, symptoms=None, confirmed="Yes")
        past = patch.object(history, "last", return_value=("2026-01-01", old))
        past.start()
        self.addCleanup(past.stop)
        save = patch.object(history, "save")
        self.save = save.start()
        self.addCleanup(save.stop)
        self.model = Mock(side_effect=[
            dict(intent="clarify", advice=False, updates=[], refers_back="same"),
            TimeoutError(), TimeoutError(),
        ])
        self.client = TestClient(create_app(hybrid(self.model)))
        self.addCleanup(self.client.close)
        self.v = self.client.post("/api/start", json={"patient": "7311"}).json()
        self.send("Good")
        self.send("Same as yesterday.")
        self.assertEqual(self.v["topic"], "pain")
        self.assertIn("4 out of 10", self.v["message"])
        self.assertIsNone(self.v["draft"]["pain"])
        with self.assertLogs("uvicorn.error", level="WARNING"):
            self.send("I think so, let me check.", status=503)

    def send(self, text="", status=200, **fields):
        response = self.client.post("/api/turn", json=dict(
            session_id=self.v["session_id"], revision=self.v["revision"], text=text, **fields))
        self.assertEqual(response.status_code, status, "Unexpected HTTP status on " + repr(text))
        if status == 200:
            self.v = response.json()

    def test_16_yes_after_timeout(self):
        """After a timeout, Yes still accepts the displayed offer locally"""
        self.send("Yes.")
        self.assertEqual(self.model.call_count, 2)
        self.assertEqual(self.v["topic"], "sleep_hours")
        self.assertEqual(self.v["draft"]["pain"], 4)
        self.assertEqual(self.v["evidence"]["pain"], "Yes.")
        self.assertIsNone(self.v["record"])
        self.save.assert_not_called()

    def test_17_replacement_does_not_leak(self):
        """A replacement score cannot carry the old offer into sleep"""
        self.send("6")
        self.assertEqual(self.v["topic"], "sleep_hours")
        self.assertEqual(self.v["draft"]["pain"], 6)
        self.model.side_effect = None
        self.model.return_value = dict(intent="clarify", advice=False, updates=[])
        self.send("Yes.")
        self.assertEqual(self.v["topic"], "sleep_hours")
        self.assertIsNone(self.v["draft"]["sleep_hours"])
        self.send("7 hours")
        self.assertEqual(self.v["draft"]["sleep_hours"], 7)
        self.assertEqual(self.v["draft"]["pain"], 6)
        self.save.assert_not_called()

    def test_18_stop_clears_offer(self):
        """A stop after a timeout clears the offer and prevents confirmation"""
        self.send("I fainted.")
        self.assertEqual(self.v["state"], "stopped")
        self.assertIsNone(self.v["previous"])
        self.assertTrue(all(value is None for value in self.v["draft"].values()))
        self.send("Yes.", status=409)
        self.save.assert_not_called()
