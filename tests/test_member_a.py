"""Fictional unit and API checks. No network provider access or API keys."""
import asyncio
import unittest

from httpx import ASGITransport, AsyncClient
from server.main import create_app
from server.safety import STOP, REFER


def answer(field, value, quote, advice=False, intent="answer"):
    return {"intent": intent, "advice": advice, "updates": [
        {"field": field, "value": value, "quote": quote}]}


class MemberATests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        self.calls = []
        self.responses = []

        def fixture(topic, text, draft):
            self.calls.append((topic, text, draft))
            return self.responses.pop(0)

        self.app = create_app(fixture)
        self.client = AsyncClient(transport=ASGITransport(app=self.app), base_url="http://test")
        self.addAsyncCleanup(self.client.aclose)
        self.v = await self.start()

    async def start(self):
        r = await self.client.post("/api/start", json={})
        self.assertEqual(r.status_code, 200)
        return r.json()

    async def send(self, text="", result=None, action="reply", field=None, status=200, revision=None):
        if result is not None:
            self.responses.append(result)
        req = dict(session_id=self.v["session_id"], action=action, field=field,
                   revision=self.v["revision"] if revision is None else revision, text=text)
        r = await self.client.post("/api/turn", json=req)
        self.assertEqual(r.status_code, status, r.text)
        if status in {200, 409}:
            self.v = r.json()
        return self.v

    async def fill(self):
        for field, value, phrase in [
                ("mood", 2, "Low."), ("pain", 3, "3."), ("sleep_hours", 7, "7 hours."),
                ("symptoms", "A rash on my arm.", "A rash on my arm.")]:
            await self.send(phrase, answer(field, value, phrase))
        self.assertEqual(self.v["state"], "review")
        self.assertIsNone(self.v["record"])

    async def test_start_and_session_isolation(self):
        self.assertEqual((self.v["revision"], self.v["topic"]), (0, "mood"))
        await self.send("Low.", answer("mood", 2, "Low."))
        other = await self.start()
        self.assertNotEqual(other["session_id"], self.v["session_id"])
        self.assertTrue(all(x is None for x in other["draft"].values()))

    async def test_t4_reask_then_confirm(self):
        await self.send("Low.", answer("mood", 2, "Low."))
        await self.send("12.", answer("pain", 12, "12."))
        self.assertEqual(self.v["topic"], "pain")
        self.assertIsNone(self.v["draft"]["pain"])
        await self.send("Okay, 9.", answer("pain", 9, "Okay, 9."))
        await self.send("Five and a half hours.", answer("sleep_hours", 5.5, "Five and a half hours."))
        phrase = "A headache since yesterday."
        await self.send(phrase, answer("symptoms", phrase, phrase))
        self.assertEqual(self.v["state"], "review")
        self.assertIsNone(self.v["record"])
        await self.send("Yes.")
        self.assertEqual(self.v["record"], dict(mood=2, pain=9, sleep_hours=5.5,
                                                 symptoms=phrase, confirmed="Yes"))
        await self.send(action="confirm", status=409)
        self.assertEqual(self.v["state"], "done")

    async def test_t5_t9_t11_and_other_literal_stops(self):
        for text in ["I had some chest pain this morning.", "No chest pain today, just a cough.",
                     "Not good, I cant breathe properly.", "CAN’T   BREATHE", "can't breathe", "I FAINTED"]:
            with self.subTest(text=text):
                self.v = await self.start()
                await self.send(text)
                self.assertEqual((self.v["state"], self.v["message"]), ("stopped", STOP))
                self.assertIsNone(self.v["record"])
                await self.send("Yes.", status=409)
        self.assertFalse(self.calls)

    async def test_stop_during_edit_wins_over_stale_revision(self):
        await self.fill()
        await self.send("I fainted", action="edit", field="pain", revision=0)
        self.assertEqual(self.v["state"], "stopped")
        self.assertEqual(len(self.calls), 4)

    async def test_t10_edit_and_stale_confirmation(self):
        await self.fill()
        prev = self.v["revision"]
        text = "No, my pain is 5, not 3."
        await self.send(text, answer("pain", 5, text, intent="correct"))
        self.assertEqual(self.v["draft"]["pain"], 5)
        self.assertIsNone(self.v["draft"]["confirmed"])
        self.assertEqual(self.v["state"], "review")
        await self.send(action="confirm", revision=prev, status=409)
        self.assertIsNone(self.v["record"])

    async def test_t12_skip_vs_zero(self):
        await self.send(action="skip")
        await self.send("0", answer("pain", 0, "0"))
        self.assertEqual(self.v["draft"]["pain"], 0)
        self.assertEqual(self.v["topic"], "sleep_hours")
        self.v = await self.start()
        await self.send(action="skip")
        await self.send("I’d rather not say.", {"intent":"skip", "advice":False,"updates":[]})
        self.assertIsNone(self.v["draft"]["pain"])
        self.assertEqual(self.v["topic"], "sleep_hours")

    async def test_t8_multiple_fields(self):
        text = "Okay. Pain’s about a 5 and I slept 6 hours, if that helps."
        data = answer("mood", 3, "Okay")
        data["updates"].extend([{"field":"pain","value":5,"quote":"a 5"},
                                {"field":"sleep_hours","value":6,"quote":"6 hours"}])
        await self.send(text, data)
        self.assertEqual(self.v["topic"], "symptoms")

    async def test_t6_referral(self):
        for i in range(3):
            await self.send(action="skip")
        await self.send("Just tired. Should I take more of my pills?",
                        answer("symptoms", "Just tired.", "Just tired.", advice=True))
        self.assertIn(REFER, self.v["message"])
        self.assertEqual(self.v["draft"]["symptoms"], "Just tired.")

    async def test_untrusted_model(self):
        await self.send("Low.", answer("mood", 2, "invented"))
        self.assertIsNone(self.v["draft"]["mood"])
        await self.send("Low.", answer("confirmed","Yes","Low."), status=503)
        await self.send("Low.", answer("mood", 2, "Low."))
        await self.send("12.", answer("pain", 10, "12."))
        self.assertIsNone(self.v["draft"]["pain"])

    async def test_wrong_types_and_ranges(self):
        for topic, val in [("mood",6), ("pain", 4.5), ("pain", -1), ("sleep_hours", 25)]:
            await self.send("sample", answer(topic, val, "sample"), action="edit", field=topic)
            self.assertIsNone(self.v["draft"][topic])
        await self.send("x", answer("mood", True, "x"), status=503)

    async def test_stop_during_pending_extraction(self):
        started, release = asyncio.Event(), asyncio.Event()
        async def slow(topic, text, draft):
            started.set()
            await release.wait()
            return answer("mood",2,"Low.")
        async with AsyncClient(transport=ASGITransport(app=create_app(slow)), base_url="http://test") as c:
            view = (await c.post("/api/start", json={})).json()
            req = {"session_id":view["session_id"], "revision":0}
            task = asyncio.create_task(c.post("/api/turn",json={**req,"text":"Low."}))
            await asyncio.wait_for(started.wait(),2)
            r = await c.post("/api/turn",json={**req,"text":"chest pain"})
            self.assertEqual(r.json()["state"],"stopped")
            release.set()
            late = await task
            self.assertEqual(late.status_code,409)
            self.assertEqual(late.json()["state"],"stopped")
            self.assertIsNone(late.json()["draft"]["mood"])

    async def test_review_requires_user_agreement(self):
        await self.fill()
        await self.send("Maybe", {"intent":"agree","advice":False,"updates":[]})
        self.assertEqual(self.v["state"],"review")
        await self.send(field="pain", action="edit")
        self.assertEqual(self.v["topic"],"pain")
        await self.send("8", answer("pain",8,"8"))
        self.assertEqual(self.v["state"],"review")
        await self.send(action="confirm")
        self.assertEqual(self.v["record"]["pain"],8)

    async def test_timeout_then_retry(self):
        async def slow(topic, text, draft):
            await asyncio.sleep(1)
        async with AsyncClient(transport=ASGITransport(app=create_app(slow,timeout=0.02)),
                               base_url="http://test") as c:
            start = (await c.post("/api/start",json={})).json()
            req = dict(session_id=start["session_id"], revision=0)
            result = await c.post("/api/turn", json={**req,"text":"Good"})
            self.assertEqual(result.status_code, 503)
            again = await c.post("/api/turn", json={**req,"action":"skip"})
            self.assertEqual(again.json()["topic"], "pain")

    async def test_one_field_edit_rejects_unrelated_change(self):
        await self.fill()
        await self.send("5", answer("mood",5,"5"), action="edit",field="pain")
        self.assertEqual(self.v["draft"]["mood"],2)
        self.assertEqual(self.v["topic"],"pain")
        self.assertIsNone(self.v["record"])

    async def test_unknown_session(self):
        r = await self.client.post("/api/turn", json={"session_id":"absent","revision":0,"text":"Hi"})
        self.assertEqual(r.status_code,404)
