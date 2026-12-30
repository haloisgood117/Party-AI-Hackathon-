"""Member B's checks. A stand-in replaces the AI, so they are free and need no key.

They show that our code is right and fits Member A's server. They do not show how
well the real AI reads: for that, run eval.pain and eval.patients.

From the backend folder: python -m unittest discover -s ../tests -v
"""
import json
import os
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch

from fastapi.testclient import TestClient

from eval.emergencies import EMERGENCIES, EVERYDAY
from eval.pain import CASES, rule
from eval.patients import PATIENTS, matches, play
from server import extract as b
from server import history
from server.flow import Session
from server.main import create_app
from server.messages import OFF_SCALE, RETRY
from server.patient_id import find_patient_id
from server.plain import plain_answer
from server.safety import SELF_HARM_STOP, STOP, must_stop
from server.schemas import Proposal, Turn


def update(field, value, quote, start=None, end=None, awake=None, add=False):
    return {"field": field, "value": value, "quote": quote, "add": add, "from": start, "to": end, "awake_minutes": awake}


def answer(*updates, intent="answer", advice=False, danger="none", hint=None, question=None, back="no"):
    return {"danger": danger, "hint": hint, "question": question, "refers_back": back, "intent": intent, "advice": advice, "updates": list(updates)}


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


def chat(*turns, patient=None):
    """Type (reply, AI answer) pairs into Member A's server. Return the last view."""
    server = TestClient(create_app(b.extract))
    view = server.post("/api/start", json={"patient": patient} if patient else {}).json()
    for text, model_answer in turns:
        with patch.object(b, "ask_gemini", lambda message: json.dumps(model_answer)):
            view = server.post("/api/turn", json={
                "session_id": view["session_id"], "revision": view["revision"], "text": text}).json()
    return view


SKIP = ("skip", None)
KNEE = ("My knee hurts.", one("symptoms", None, "My knee hurts."))


FIRST_DAY = [("Good.", None), ("4", None), ("7 hours", None), KNEE, ("Yes.", None)]


class MemoryTests(unittest.TestCase):
    def setUp(self):
        folder = tempfile.TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        change = patch.object(history, "FILE", Path(folder.name) / "history.db")
        change.start()
        self.addCleanup(change.stop)

    def test_the_next_check_in_follows_up_on_last_time(self):
        self.assertEqual(chat(*FIRST_DAY, patient="1042")["state"], "done")
        view = chat(patient="1042")
        self.assertIn("Welcome back", view["message"])
        self.assertEqual(view["previous"]["pain"], 4)
        view = chat(SKIP, SKIP, SKIP, patient="1042")
        self.assertIn("Last time you mentioned “My knee hurts”. Is that still bothering you", view["message"])

    def test_still_there_gone_and_something_new(self):
        chat(*FIRST_DAY, patient="1042")
        new = "Still there, and I have a cough."
        for reply, recorded in [
                (("Yes.", None), "My knee hurts."), (("No.", None), None), (SKIP, None),
                (("It cleared up.", answer(intent="nothing_to_report", back="gone")), None),
                ((new, answer(update("symptoms", None, "I have a cough."), back="same")), "My knee hurts. I have a cough.")]:
            with self.subTest(reply[0]):
                view = chat(SKIP, SKIP, SKIP, reply, patient="1042")
                self.assertEqual((view["state"], view["draft"]["symptoms"]), ("review", recorded))

    def test_same_as_last_time_is_offered_and_never_assumed(self):
        chat(*FIRST_DAY, patient="1042")
        same = ("Same as last time.", answer(intent="clarify", back="same"))
        view = chat(SKIP, same, patient="1042")
        self.assertIn("Last time you said 4 out of 10", view["message"])
        self.assertIsNone(view["draft"]["pain"])
        self.assertEqual(chat(SKIP, same, ("Yes.", None), patient="1042")["draft"]["pain"], 4)
        self.assertEqual(chat(SKIP, same, ("6", None), patient="1042")["draft"]["pain"], 6)
        self.assertEqual(chat(SKIP, same, ("No.", None), patient="1042")["topic"], "pain")

    def test_patients_are_kept_apart_and_can_be_forgotten(self):
        chat(*FIRST_DAY, patient="1042")
        self.assertIsNone(chat(patient="2077")["previous"])
        self.assertIsNone(chat()["previous"])
        TestClient(create_app(b.extract)).post("/api/forget", json={"patient": "1042"})
        self.assertIsNone(chat(patient="1042")["previous"])

    def test_only_confirmed_records_are_remembered(self):
        chat(*FIRST_DAY[:-1], patient="1042")
        chat(("Good.", None), ("I fainted", None), patient="1042")
        self.assertIsNone(chat(patient="1042")["previous"])

    def test_a_broken_file_does_not_stop_a_check_in(self):
        history.FILE.write_text("not a database " * 100)
        self.assertEqual(chat(*FIRST_DAY, patient="1042")["state"], "done")

    def test_the_patient_can_type_their_number(self):
        first = chat(("1042", None))
        self.assertEqual((first["patient"], first["topic"]), ("1042", "mood"))
        self.assertIn("nice to meet you", first["message"])
        chat(("I’m patient 1042.", None), *FIRST_DAY)
        again = chat(("My patient number is 1042", None))
        self.assertIn("Thanks, patient 1042. Welcome back", again["message"])
        self.assertEqual(again["previous"]["symptoms"], "My knee hurts.")
        self.assertIsNone(chat(("2077", None))["previous"])

    def test_a_number_given_with_an_answer_keeps_both(self):
        chat(*FIRST_DAY, patient="1042")
        text = "Patient 1042 here, feeling good."
        view = chat((text, one("mood", 4, "feeling good")))
        self.assertEqual((view["patient"], view["draft"]["mood"], view["topic"]), ("1042", 4, "pain"))
        self.assertEqual(view["previous"]["pain"], 4)

    def test_other_numbers_are_not_patient_numbers(self):
        for topic, text in [("sleep_hours", "2230"), ("sleep_hours", "2230 to 0600"), ("pain", "1000"), ("mood", "5"),
                            ("mood", "104"), ("mood", "123456789"), ("symptoms", "I took 1000 mg"), ("symptoms", "my patience is 1000")]:
            with self.subTest(text):
                self.assertEqual(find_patient_id(topic, text), (None, False))

    def test_an_emergency_beats_a_patient_number(self):
        self.assertEqual(chat(("Patient 1042, I fainted", None))["state"], "stopped")

    def test_strange_patient_ids_are_refused(self):
        server = TestClient(create_app(b.extract))
        for patient in ("", "ana", "123", "123456789", "10 42", "../1042", "1042; DROP TABLE checkins"):
            self.assertEqual(server.post("/api/start", json={"patient": patient}).status_code, 422)


class MemberBTests(unittest.TestCase):
    def test_the_patients_question_is_passed_on(self):
        text = "A rash on my arm. Is it from the new cream?"
        view = chat(SKIP, SKIP, SKIP, (text, answer(update("symptoms", None, "A rash on my arm."), advice=True,
                                                    question="Is it from the new cream?")), ("Yes.", None))
        self.assertEqual((view["state"], view["questions"]), ("done", ["Is it from the new cream?"]))
        self.assertEqual(view["record"]["symptoms"], "A rash on my arm.")

    def test_spelling_mistakes_are_understood(self):
        for topic, text, value in [("pain", "abt a sevn", 7), ("pain", "pian is 6", 6), ("sleep_hours", "eihgt hours i thnk", 8)]:
            self.assertEqual(extract_with(one(topic, value, text), topic, text)["updates"][0]["value"], value)
        self.assertTrue(must_stop("i cant breath"))

    def test_the_emergency_check_really_tests_the_ai(self):
        for reply in EMERGENCIES + EVERYDAY:
            self.assertFalse(must_stop(reply), reply)
            self.assertNotIn(reply, b.PROMPT)

    def test_a_hint_leads_to_a_question_about_it(self):
        text = "Okay, but something feels off."
        view = chat((text, answer(update("mood", 3, "Okay"), hint="something feels off")), SKIP, SKIP)
        self.assertEqual(view["topic"], "symptoms")
        self.assertIn("You said “something feels off”", view["message"])

    def test_a_hint_at_the_summary_reopens_symptoms(self):
        view = chat(SKIP, SKIP, SKIP, KNEE, ("Yes, but I feel strange.", answer(intent="agree", hint="I feel strange")))
        self.assertEqual((view["state"], view["topic"]), ("ask", "symptoms"))
        self.assertEqual(view["draft"]["symptoms"], "My knee hurts.")

    def test_an_invented_hint_is_dropped(self):
        got = extract_with(answer(update("mood", 3, "Okay"), hint="I feel dizzy"), "mood", "Okay, I suppose")
        self.assertNotIn("hint", got)

    def test_real_pain_leads_to_a_question_about_where(self):
        view = chat(SKIP, ("7", None), SKIP)
        self.assertIn("Where does it hurt", view["message"])
        view = chat(SKIP, ("7", None), SKIP, ("No.", None))
        self.assertEqual(view["topic"], "symptoms")                     # asked once more, because pain is 7
        view = chat(SKIP, ("7", None), SKIP, ("No.", None), ("No.", None))
        self.assertEqual((view["state"], view["draft"]["symptoms"]), ("review", None))
        view = chat(SKIP, ("2", None), SKIP, ("No.", None))
        self.assertEqual(view["state"], "review")                       # not for mild pain

    def test_a_symptom_mentioned_early_is_kept_and_followed_up(self):
        early = ("Low, my knee hurts.", answer(update("mood", 2, "Low"), update("symptoms", None, "my knee hurts")))
        view = chat(early, SKIP, SKIP)
        self.assertIn("You mentioned “my knee hurts”", view["message"])
        for reply, kept in ((("No.", None), "my knee hurts"), (SKIP, "my knee hurts"),
                            (("Also a cough.", one("symptoms", None, "Also a cough.")), "my knee hurts Also a cough.")):
            view = chat(early, SKIP, SKIP, reply)
            self.assertEqual((view["state"], view["draft"]["symptoms"]), ("review", kept))

    def test_an_extra_symptom_is_added_and_not_swapped_in(self):
        text = "I also have a cough."
        view = chat(SKIP, SKIP, SKIP, KNEE, (text, answer(update("symptoms", None, text, add=True), intent="correct")))
        self.assertEqual((view["state"], view["draft"]["symptoms"]), ("review", "My knee hurts. I also have a cough."))

    def test_a_corrected_symptom_is_replaced(self):
        text = "No, it’s my hip that hurts."
        view = chat(SKIP, SKIP, SKIP, KNEE, (text, answer(update("symptoms", None, "my hip that hurts."), intent="correct")))
        self.assertEqual(view["draft"]["symptoms"], "my hip that hurts.")

    def test_an_emergency_in_other_words_stops_the_chat(self):
        for danger, message in (("emergency", STOP), ("self_harm", SELF_HARM_STOP)):
            with self.subTest(danger):
                view = chat(SKIP, ("My chest feels tight.", answer(danger=danger)))
                self.assertEqual((view["state"], view["message"], view["record"]), ("stopped", message, None))

    def test_very_long_text_is_refused(self):
        server = TestClient(create_app(b.extract))
        view = server.post("/api/start", json={}).json()
        turn = {"session_id": view["session_id"], "revision": 0, "text": "a" * 1001}
        self.assertEqual(server.post("/api/turn", json=turn).status_code, 422)

    def test_cannot_breathe_stops_without_the_ai(self):
        with patch.object(b, "ask_gemini", side_effect=AssertionError("the AI was called")):
            for text in ("I cannot breathe", "I can not  breathe", "I can`t breathe", "chest-pain", "chest, pain"):
                self.assertEqual(chat((text, None))["state"], "stopped")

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

    def test_plain_answers_use_no_ai_request(self):
        with patch.object(b, "ask_gemini", side_effect=AssertionError("the AI was called")):
            for topic, text, value in [
                    ("mood", "Low.", 2), ("mood", "very good", 5), ("pain", "Zero.", 0), ("pain", "12.", 12), ("pain", "3/10", 3),
                    ("pain", "5 out of 10", 5), ("sleep_hours", "7.5", 7.5), ("sleep_hours", "Eight hours.", 8)]:
                with self.subTest(text):
                    got = b.extract(topic, text, {})
                    Proposal.model_validate(got)
                    self.assertEqual(got["updates"], [{"field": topic, "value": value, "quote": text}])
            self.assertEqual(b.extract("symptoms", "No.", {})["intent"], "none")

    def test_anything_more_than_a_plain_answer_goes_to_the_ai(self):
        for topic, text in [("mood", "Not good"), ("mood", "Good, but my chest is tight"), ("pain", "3 or 4"), ("pain", "7 hours"),
                            ("pain", "-2"), ("sleep_hours", "90 minutes"), ("sleep_hours", "7?"), ("symptoms", "No, but I feel faint"),
                            ("symptoms", "None. Should I stop my pills?"), ("review", "5")]:
            with self.subTest(text):
                self.assertIsNone(b.plain_answer(topic, text))

    def test_a_backup_model_answers_when_the_first_is_out_of_requests(self):
        def call(model, message):
            asked.append(model)
            if len(asked) == 1:
                raise b.ExtractError("busy", daily=True)
            return "from the backup"
        asked = []
        with patch.object(b, "call_model", call), patch.object(b, "BACKUP_MODELS", ["backup"]):
            self.assertEqual(b.ask_gemini("{}"), "from the backup")
        self.assertEqual(asked, [b.MODEL, "backup"])

    def test_everyday_ways_of_saying_a_number(self):
        for topic, text, value in [
                ("pain", "It doesn’t hurt today.", 0), ("pain", "I’m pain free.", 0), ("pain", "Nothing, I feel fine.", 0),
                ("pain", "Five out of ten.", 5), ("sleep_hours", "90 minutes.", 1.5), ("sleep_hours", "Forty-five minutes", 0.75),
                ("sleep_hours", "Half an hour.", 0.5), ("sleep_hours", "Thirteen hours!", 13), ("sleep_hours", "Not a wink.", 0),
                ("sleep_hours", "I didn’t sleep at all.", 0), ("sleep_hours", "6 hours 20 minutes", 6.33)]:
            with self.subTest(text):
                self.assertEqual(extract_with(one(topic, value, text), topic, text)["updates"][0]["value"], value)

    def test_vague_words_do_not_let_a_guess_through(self):
        for topic, text, guess in [
                ("pain", "It doesn’t hurt much.", 0), ("pain", "Nothing helps.", 0), ("pain", "It hurts.", 5),
                ("sleep_hours", "I didn’t sleep well.", 0), ("sleep_hours", "A few minutes here and there.", 0.5),
                ("sleep_hours", "Slept badly.", 4)]:
            with self.subTest(text):
                self.assertEqual(extract_with(one(topic, guess, text), topic, text)["updates"], [])

    def test_guesses_and_invented_quotes_are_dropped(self):
        for topic, text, model_answer in [
                ("pain", "It’s bad.", one("pain", 8, "It's bad.")),
                ("pain", "It hurts.", one("pain", 5, "about a 5")),
                ("sleep_hours", "I slept fine.", one("sleep_hours", 8, "I slept fine.")),
                ("sleep_hours", "Went to bed late.", answer(update("sleep_hours", None, "Went to bed late.", "23:00", "06:30"))),
                ("symptoms", "Should I rest?", one("symptoms", None, "Should I rest?"))]:
            with self.subTest(text):
                self.assertEqual(extract_with(model_answer, topic, text), {"intent": "clarify", "advice": False, "updates": []})

    def test_the_chat_is_cheerful_only_when_that_fits(self):
        """No exclamation marks on a hard day, and never any medical advice, whichever lines get picked."""
        def talk(*replies):
            session, said = Session(), []
            for text in replies:
                view = session.local_action(Turn(session_id=session.id, revision=session.revision, text=text))
                view = view or session.apply(Turn(session_id=session.id, revision=session.revision, text=text),
                                             Proposal.model_validate(plain_answer(session.topic, text)))
                said.append(view.message)
            return session, said
        for _ in range(20):
            session, said = talk("good", "0", "8", "none", "yes")
            self.assertEqual(session.state, "done")
            self.assertTrue(all("!" in line for line in (said[0], said[1], said[2], said[3], said[4])), said)
            for hard in (("low", "2", "8", "none", "yes"), ("good", "9", "3", "skip", "skip", "yes")):
                session, said = talk(*hard)
                self.assertNotIn("!", " ".join(said if hard[0] == "low" else said[1:]), said)

    def test_asking_again_uses_different_words_and_keeps_the_key_words(self):
        for topic, lines in RETRY.items():
            session = Session(topic=topic)
            first, second = session.retry(topic).message, session.retry(topic).message
            self.assertNotEqual(first, second)
            for line in lines:
                self.assertIn("skip", line)
        for topic, word in (("pain", "whole number"), ("sleep_hours", "sleep"), ("symptoms", "bothering you|symptoms")):
            for line in RETRY[topic] + (OFF_SCALE["pain"] if topic == "pain" else []):
                self.assertRegex(line, word)

    def check_evidence(self, cases):
        """Each case: topic, reply, what the AI said, and the value that should be accepted. None means ask again."""
        for topic, text, said, value in cases:
            with self.subTest(text=text, said=said):
                got = extract_with(answer(said), topic, text)["updates"]
                self.assertEqual(next((u["value"] for u in got if u["field"] == topic), None), value)

    def test_a_number_must_be_the_answer_and_not_just_in_the_reply(self):
        two_days, two_topics = "It was 8 yesterday, today it’s 5.", "I slept 6 hours. My pain is 3."
        self.check_evidence([
            ("pain", two_days, update("pain", 8, "today it’s 5"), None), ("pain", two_days, update("pain", 8, "It was 8 yesterday"), None),
            ("pain", two_days, update("pain", 5, "today it’s 5"), 5), ("pain", "Started at 7, it’s a 4 now.", update("pain", 7, "Started at 7"), None),
            ("pain", two_topics, update("pain", 6, "I slept 6 hours"), None), ("pain", two_topics, update("pain", 3, "My pain is 3."), 3),
            ("pain", two_topics, update("pain", 6, "My pain is 3."), None), ("sleep_hours", two_topics, update("sleep_hours", 3, "My pain is 3."), None),
            ("pain", "3 or 4", update("pain", 3, "3 or 4"), None), ("pain", "Between 4 and 7.", update("pain", 4, "Between 4 and 7."), None),
            ("pain", "It’s a 4. No wait, more like a 6.", update("pain", 4, "It’s a 4"), None),
            ("pain", "I took 5 mg.", update("pain", 5, "5 mg"), None), ("pain", "Took it at 7:30, still sore.", update("pain", 7, "7:30"), None),
            ("mood", "Low, honestly.", update("mood", 5, "Low"), None), ("mood", "Not good.", update("mood", 2, "Not good."), 2)])

    def test_sleep_must_match_the_times_and_lengths_they_gave(self):
        night, awake = "In bed at 10, up at 6.", "In bed at 10, up at 6, awake for an hour."
        self.check_evidence([
            ("sleep_hours", night, update("sleep_hours", None, night, "22:00", "06:00", 0), 8),
            ("sleep_hours", night, update("sleep_hours", None, night, "22:00", "06:00", 120), None),
            ("sleep_hours", awake, update("sleep_hours", None, awake, "22:00", "06:00", 60), 7),
            ("sleep_hours", awake, update("sleep_hours", None, awake, "22:00", "06:00", 180), None),
            ("sleep_hours", "From 11 to 6:30.", update("sleep_hours", None, "From 11 to 6:30.", "23:00", "06:00", 0), None),
            ("sleep_hours", "9pm til 5am", update("sleep_hours", None, "9pm til 5am", "21:00", "05:00", 0), 8),
            ("sleep_hours", "I think I got 7 hours.", update("sleep_hours", 7.75, "7 hours"), None), ("sleep_hours", "5 to 7 hours", update("sleep_hours", 5, "5 to 7 hours"), None),
            ("sleep_hours", "Five and a half hours.", update("sleep_hours", 5, "Five and a half hours."), None),
            ("sleep_hours", "Five and a half hours.", update("sleep_hours", 5.5, "Five and a half hours."), 5.5),
            ("sleep_hours", "I think about seven hours.", update("sleep_hours", 7.5, "about seven hours"), None),
            ("sleep_hours", "I think about seven hours.", update("sleep_hours", 7, "about seven hours"), 7),
            ("sleep_hours", "From 11 to 6:30.", update("sleep_hours", None, "From 11 to 6:30.", "23:00", "06:30", 0), 7.5),
            ("sleep_hours", "Only 5 minutes.", update("sleep_hours", 5, "Only 5 minutes."), None)])

    def test_a_symptom_must_be_a_whole_phrase_and_the_patients_own(self):
        self.check_evidence([
            ("symptoms", "I have a headache.", update("symptoms", None, "head"), None),
            ("symptoms", "I have no fever, just a cough.", update("symptoms", None, "fever"), None),
            ("symptoms", "I have no fever, just a cough.", update("symptoms", None, "just a cough."), "just a cough."),
            ("symptoms", "My son has a fever, I’m fine.", update("symptoms", None, "fever"), None),
            ("symptoms", "My wife is worried and I feel dizzy.", update("symptoms", None, "I feel dizzy."), "I feel dizzy.")])

    def test_quotes_come_back_in_the_patients_own_characters(self):
        got = extract_with(one("pain", 5, "Pain's about a 5"), "pain", "Pain’s about a 5")
        self.assertEqual(got["updates"][0]["quote"], "Pain’s about a 5")

    def test_broken_answers_are_errors(self):
        for raw in ("not json", "{}", "null", '{"intent":"answer","advice":false,"updates":[{"field":"pain"}]}'):
            with self.subTest(raw), self.assertRaises(b.ExtractError) as caught:
                extract_with(raw, "pain", "Maybe a 3.")
            self.assertEqual(caught.exception.code, "bad_answer")

    def test_missing_key_is_an_error(self):
        with patch.dict(os.environ, {"GEMINI_API_KEY": ""}), self.assertRaises(b.ExtractError) as caught:
            b.extract("pain", "Maybe a 3.", {})
        self.assertEqual(caught.exception.code, "no_key")

    def test_the_simple_rule_scores_5_of_10(self):
        self.assertEqual(sum(rule(reply) == right for reply, right in CASES), 5)
