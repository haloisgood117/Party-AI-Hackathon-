"""B's offline checks. Inject a model proposal into the real evidence filter."""
import unittest
from server.extract import clean


class NumericEvidenceTests(unittest.TestCase):
    def updates(self, text, field, value, quote, **times):
        item = {"field": field, "value": value, "quote": quote, "add": False, **times}
        answer = {"intent": "correct", "danger": "none", "advice": False, "updates": [item]}
        return clean(answer, "review", text)["updates"]

    def test_rejected_number_is_dropped_even_if_quoted_alone(self):
        for text, fragment, refused in [
            ("No, my pain is 5, not 3.", "3", 3),
            ("Not a three. My pain is five.", "three", 3),
            ("My pain isn't 4, it's 6.", "4", 4),
            ("Make that 1 instead of 0.", "0", 0),
            ("Pain is 6 rather than 8.", "8", 8),
        ]:
            for quote in (fragment, text):
                with self.subTest(text=text, quote=quote):
                    self.assertEqual(self.updates(text, "pain", refused, quote), [])

    def test_change_from_one_number_to_another(self):
        for text, field, old, new in [
            ("Change my pain from 3 to 5.", "pain", 3, 5), ("Can you change the 3 to a 5?", "pain", 3, 5),
            ("Please change pain from three to five", "pain", 3, 5), ("Change my sleep from 6 hours to 7 hours.", "sleep_hours", 6, 7),
        ]:
            with self.subTest(text=text):
                self.assertEqual(self.updates(text, field, old, text), [])
                self.assertEqual(self.updates(text, field, new, text)[0]["value"], new)
        for value in (3, 5):  # still a range, so ask again
            self.assertEqual(self.updates("It goes from 3 to 5.", "pain", value, "from 3 to 5"), [])

    def test_ruled_out_sleep(self):
        text = "It was not 7 hours, I slept 6 hours."
        self.assertEqual(self.updates(text, "sleep_hours", 7, "7 hours"), [])
        self.assertEqual(self.updates(text, "sleep_hours", 6, "6 hours")[0]["value"], 6)
        text = "Pain is 5, not 3, and I slept 3 hours."
        self.assertEqual(self.updates(text, "sleep_hours", 3, "I slept 3 hours")[0]["value"], 3)
        self.assertEqual(self.updates(text, "pain", 3, "3"), [])

    def test_supported_numbers_still_pass(self):
        for text, value in [
            ("No, my pain is 5, not 3.", 5),
            ("Pain is 6 rather than 8.", 6),
            ("Pain 3. I slept 6 hours, not 3 hours.", 3),
            ("It was not 10. It is 1.", 1),
            ("Make it zero, not 4.", 0),
        ]:
            with self.subTest(text=text):
                update, = self.updates(text, "pain", value, text)
                self.assertEqual(update["value"], value)

    def test_t7_uses_the_full_reply_for_the_interval(self):
        text = "In bed at 10, up at 6, but awake for an hour in the middle."
        update, = self.updates(text, "sleep_hours", None, "In bed at 10, up at 6",
                               **{"from": "22:00", "to": "06:00", "awake_minutes": 60})
        self.assertEqual((update["value"], update["quote"]), (7, text))

    def test_cannot_invent_time_awake_or_a_source_quote(self):
        text = "From 11 to 6:30."
        for quote, awake in [(text, 60), ("I slept peacefully.", 0)]:
            with self.subTest(quote=quote, awake=awake):
                self.assertEqual(self.updates(text, "sleep_hours", None, quote,
                                              **{"from": "23:00", "to": "06:30",
                                                 "awake_minutes": awake}), [])
