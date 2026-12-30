import unittest

from unittest.mock import Mock
from fastapi.testclient import TestClient

from server.main import create_app


class EvidenceTests(unittest.TestCase):

    def setUp(self):

        self.extract = Mock()

        self.client = TestClient(
            create_app(extractor=self.extract)
        )

        self.addCleanup(self.client.close)

        self.v = self.client.post(
            "/api/start"
        ).json()

    def send(self, text, *updates, **controls):

        self.extract.return_value = {
            "intent": (
                "correct"
                if self.v["state"] == "review"
                else "answer"
            ),
            "advice": False,
            "updates": [
                {
                    "field": f,
                    "value": v,
                    "quote": q,
                }
                for f, v, q in updates
            ],
        }

        response = self.client.post(
            "/api/turn",
            json={
                "session_id": self.v["session_id"],
                "revision": self.v["revision"],
                "text": text,
                **controls,
            },
        )

        self.assertEqual(response.status_code, 200)

        self.v = response.json()

    def review(self):

        self.send(
            "Good, pain 5",
            ("mood", 4, "Good"),
            ("pain", 5, "pain 5"),
        )

        self.send(
            "6.5",
            ("sleep_hours", 6.5, "6.5"),
        )

        self.send("skip")

        self.assertEqual(
            self.v["state"], "review"
        )

        self.assertEqual(
            self.v["corrections"], []
        )

    def test_edit(self):

        self.review()

        self.send(
            "pain 0",
            ("pain", 0, "pain 0"),
        )

        self.assertEqual(
            self.v["evidence"]["pain"],
            "pain 0",
        )

        self.assertEqual(
            self.v["evidence"]["mood"],
            "Good",
        )

        change, = self.v["corrections"]

        self.assertEqual(change["before"], 5)
        self.assertEqual(change["after"], 0)

        self.assertEqual(
            change["previous_quote"],
            "pain 5",
        )

        self.assertEqual(
            change["revision"],
            self.v["revision"],
        )

        self.assertIsNone(self.v["record"])

        self.send("Yes")

        self.assertEqual(
            self.v["record"],
            {
                "mood": 4,
                "pain": 0,
                "sleep_hours": 6.5,
                "symptoms": None,
                "confirmed": "Yes",
            },
        )

    def test_invalid_edit(self):

        self.review()

        self.send(
            "pain 12",
            ("pain", 12, "pain 12"),
        )

        self.assertEqual(
            self.v["draft"]["pain"], 5
        )

        self.assertEqual(
            self.v["evidence"]["pain"],
            "pain 5",
        )

        self.assertEqual(
            self.v["corrections"], []
        )

    def test_skip_and_stop(self):

        self.review()

        self.send(
            "",
            action="edit",
            field="pain",
        )

        self.send("skip")

        self.assertNotIn(
            "pain",
            self.v["evidence"],
        )

        self.assertIsNone(
            self.v["corrections"][0]["after"]
        )

        self.send("No chest pain today")

        self.assertEqual(
            self.v["state"], "stopped"
        )

        self.assertEqual(
            self.v["evidence"], {}
        )

        self.assertEqual(
            self.v["corrections"], []
        )