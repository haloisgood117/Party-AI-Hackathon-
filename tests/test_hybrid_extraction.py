import unittest

from unittest.mock import Mock
from fastapi.testclient import TestClient

from server.hybrid import hybrid
from server.main import create_app


class HybridTests(unittest.TestCase):

    def setUp(self):

        self.remote = Mock(return_value={
            "intent": "clarify",
            "advice": False,
            "updates": [],
        })

        self.client = TestClient(
            create_app(extractor=hybrid(self.remote))
        )

        self.addCleanup(self.client.close)

        self.view = self.client.post("/api/start").json()

    def send(self, text, status=200):

        response = self.client.post(
            "/api/turn",
            json={
                "session_id": self.view["session_id"],
                "revision": self.view["revision"],
                "text": text,
            },
        )

        self.assertEqual(response.status_code, status)

        if status == 200:
            self.view = response.json()

        return self.view

    def test_local(self):

        self.assertEqual(
            self.send("Good")["topic"],
            "pain",
        )

        for bad in ("12.", "6.5", "-1"):
            self.assertEqual(
                self.send(bad)["topic"],
                "pain",
            )

        self.assertEqual(
            self.send("Pain 3")["draft"]["pain"],
            3,
        )

        self.assertEqual(
            self.send("25")["topic"],
            "sleep_hours",
        )

        self.send("6.5 hours")

        self.assertEqual(
            self.send("skip")["state"],
            "review",
        )

        self.assertIsNone(
            self.send("pain 0")["record"]
        )

        self.assertEqual(
            self.send("Yes")["record"],
            {
                "mood": 4,
                "pain": 0,
                "sleep_hours": 6.5,
                "symptoms": None,
                "confirmed": "Yes",
            },
        )

        self.remote.assert_not_called()

    def test_fallback(self):

        self.send("Good")

        draft = self.view["draft"]
        text = "My pain is not 8 but 9"

        self.send(text)

        self.remote.assert_called_once_with(
            "pain",
            text,
            draft,
        )

    def test_stop(self):

        self.assertEqual(
            self.send("No chest pain today")["state"],
            "stopped",
        )

        self.assertIsNone(self.view["record"])

        self.remote.assert_not_called()

    def test_recovery(self):

        self.send("Good")

        self.remote.side_effect = RuntimeError("offline")

        self.send("It hurts", 503)

        self.assertEqual(
            self.send("3/10")["topic"],
            "sleep_hours",
        )

        self.assertEqual(self.remote.call_count, 1)
    