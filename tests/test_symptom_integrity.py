"""A's session checks. Controlled proposals stand in for the extractor."""
import unittest

from server.flow import Session
from server.safety import REFER, STOP
from server.schemas import Proposal, Record, Turn


def symptom(quote):
    return dict(field="symptoms", value=quote, quote=quote)


class SymptomIntegrityTests(unittest.TestCase):
    def setUp(self):
        self.session = Session(
            topic="symptoms", draft=Record(mood=4, pain=3, sleep_hours=7),
            evidence={"mood": "Good", "pain": "3", "sleep_hours": "7 hours"},
        )

    def turn(self, text="", **fields):
        return Turn(session_id=self.session.id, revision=self.session.revision,
                    text=text, **fields)

    def apply(self, text, intent="none", *, updates=(), advice=False, **fields):
        result = Proposal(intent=intent, advice=advice, updates=list(updates), **fields)
        return self.session.apply(self.turn(text), result)

    def assert_retry(self, view):
        self.assertEqual((view.state, view.topic), ("ask", "symptoms"))
        self.assertIsNone(view.record)
        self.assertIsNone(view.draft.confirmed)

    def test_unfounded_none_retries_then_preserves_answer(self):
        before = self.session.view().model_dump()
        view = self.apply("ache")
        self.assert_retry(view)
        self.assertEqual(view.draft.model_dump(), before["draft"])
        self.assertEqual(view.evidence, before["evidence"])
        self.assertFalse(self.session.symptoms_asked)
        self.assertGreater(view.revision, before["revision"])
        phrase = "My knee aches."
        view = self.apply(phrase, "answer", updates=[symptom(phrase)])
        self.assertEqual(view.state, "review")
        self.assertEqual(view.evidence["symptoms"], phrase)
        self.assertIsNone(view.record)
        done = self.session.local_action(self.turn(action="confirm"))
        self.assertEqual((done.record.symptoms, done.record.confirmed), (phrase, "Yes"))

    def test_unchanged_is_a_quote_even_if_misread_as_none(self):
        self.session.draft.pain = 6
        view = self.apply("Nothing new.")
        self.assertEqual(view.state, "review")
        self.assertEqual(view.evidence["symptoms"], "Nothing new.")
        done = self.session.local_action(self.turn("Yes."))
        self.assertEqual(done.record.symptoms, "Nothing new.")

    def test_another_unchanged_reply_keeps_original_spelling(self):
        view = self.apply("No changes today!", "clarify")
        self.assertEqual(view.state, "review")
        self.assertEqual(view.draft.symptoms, "No changes today!")

    def test_no_prefix_does_not_authorize_empty_symptoms(self):
        self.assert_retry(self.apply("No fever, but my knee hurts."))

    def test_false_skip_requires_clarification(self):
        view = self.apply("My ankle hurts.", "skip")
        self.assert_retry(view)
        self.assertNotIn("symptoms", self.session.skipped)

    def test_explicit_decline_still_skips(self):
        view = self.apply("I'd rather not say.", "skip")
        self.assertEqual(view.state, "review")
        self.assertIn("symptoms", self.session.skipped)
        self.assertIsNone(view.draft.symptoms)

    def test_skip_button_still_works(self):
        view = self.session.local_action(self.turn(action="skip"))
        self.assertEqual(view.state, "review")
        self.assertIn("symptoms", self.session.skipped)
        self.assertIsNone(view.draft.symptoms)

    def test_explicit_none_is_not_a_skip(self):
        view = self.apply("No symptoms.")
        self.assertEqual(view.state, "review")
        self.assertIsNone(view.draft.symptoms)
        self.assertNotIn("symptoms", self.session.skipped)

    def test_misread_edit_cannot_clear_existing_quote(self):
        first = self.apply("Cough", "answer", updates=[symptom("Cough")])
        self.session.local_action(self.turn(action="edit", field="symptoms"))
        view = self.apply("Sore arm")
        self.assert_retry(view)
        self.assertEqual(view.draft.symptoms, "Cough")
        self.assertEqual(view.evidence, first.evidence)
        self.assertEqual(view.corrections, [])
        self.assert_retry(self.apply("No changes."))
        self.assertEqual(self.session.draft.symptoms, "Cough")
        corrected = self.apply("Sore arm", "answer", updates=[symptom("Sore arm")])
        self.assertEqual(corrected.draft.symptoms, "Sore arm")
        self.assertEqual(corrected.corrections[0].previous_quote, "Cough")

    def test_conflicting_proposal_cannot_discard_an_update(self):
        self.assert_retry(self.apply("Cough", updates=[symptom("Cough")]))

    def test_false_gone_cannot_bypass_the_check_for_returning_patients(self):
        self.session.previous = Record(symptoms="Cough", confirmed="Yes")
        self.assert_retry(self.apply("My ankle aches.", refers_back="gone"))
        self.assertEqual(self.session.previous.symptoms, "Cough")

    def test_advice_referral_survives_retry(self):
        question = "Should I take more of my pills?"
        view = self.apply("A headache. " + question, advice=True, question=question)
        self.assert_retry(view)
        self.assertIn(REFER, view.message)
        self.assertEqual(view.questions, [question])

    def test_danger_still_wins(self):
        view = self.apply("Something is wrong.", danger="emergency")
        self.assertEqual((view.state, view.message), ("stopped", STOP))
        self.assertFalse(view.evidence)
        self.assertIsNone(view.record)
