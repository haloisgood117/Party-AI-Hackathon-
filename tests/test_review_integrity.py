"""A's offline review checks. Use controlled proposals to isolate session logic."""
import unittest
from server.flow import Session
from server.schemas import Proposal, Record, Turn


class ReviewIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.session = Session(
            state="review", topic=None, symptoms_asked=True,
            draft=Record(mood=2, pain=3, sleep_hours=7, symptoms="A rash on my arm."),
            evidence={"mood": "Low", "pain": "3.", "sleep_hours": "7 hours",
                      "symptoms": "A rash on my arm."},
        )
        self.before = self.session.view().model_dump()

    def correct(self, text, *items):
        turn = Turn(session_id=self.session.id, revision=self.session.revision, text=text)
        proposal = Proposal(intent="correct", advice=False, updates=[
            dict(field=k, value=v, quote=q) for k, v, q in items
        ])
        return self.session.apply(turn, proposal)

    def assert_unchanged(self, view):
        self.assertEqual(view.state, "review")
        self.assertIsNone(view.record)
        self.assertEqual(view.draft.model_dump(), self.before["draft"])
        self.assertEqual(view.evidence, self.before["evidence"])
        self.assertEqual(view.corrections, [])
        self.assertIn("unchanged", view.message.lower())
        self.assertGreater(view.revision, self.before["revision"])

    def test_duplicate_does_not_claim_success_or_replace_quote(self):
        text = "No, my pain is 5, not 3."
        self.assert_unchanged(self.correct(text, ("pain", 3, text)))

    def test_empty_correction_asks_for_clarification(self):
        self.assert_unchanged(self.correct("That number is off."))

    def test_mixed_correction_preserves_unchanged_evidence(self):
        view = self.correct("Pain is 5, still 7 hours.",
                            ("pain", 5, "Pain is 5"), ("sleep_hours", 7, "still 7 hours"))
        self.assertEqual(view.evidence["sleep_hours"], "7 hours")
        self.assertEqual(view.draft.pain, 5)
        self.assertEqual([c.field for c in view.corrections], ["pain"])

    def test_retry_and_fresh_confirmation(self):
        self.correct("Pain 3", ("pain", 3, "Pain 3"))
        view = self.correct("My pain is 5.", ("pain", 5, "My pain is 5."))
        self.assertEqual(view.state, "review")
        self.assertIsNone(view.record)
        change, = view.corrections
        self.assertEqual((change.before, change.after, change.previous_quote), (3, 5, "3."))
        done = self.session.local_action(Turn(session_id=view.session_id,
                                              revision=view.revision, action="confirm"))
        self.assertEqual((done.record.pain, done.record.confirmed), (5, "Yes"))
