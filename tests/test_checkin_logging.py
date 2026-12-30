"""Offline 503 diagnostics. No provider SDK or key needed."""
import asyncio
import unittest

from httpx import ASGITransport, AsyncClient
from server.main import create_app


class ExtractError(Exception):
    def __init__(self, code):
        self.code = code
        super().__init__("fake-secret")


class DiagnosticTests(unittest.IsolatedAsyncioTestCase):
    async def check_failure(self, fn, reason, timeout=3):
        app = create_app(fn, timeout=timeout)
        async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test") as c:
            sid = (await c.post("/api/start")).json()["session_id"]
            body = dict(session_id=sid, revision=0, text="fictional-private-reply")
            with self.assertLogs("uvicorn.error", level="WARNING") as captured:
                r = await c.post("/api/turn", json=body)
            self.assertEqual(r.status_code, 503)
            self.assertEqual(r.json(), {"detail": "Extraction unavailable. Retry or skip this question."})
            log, = captured.output
            self.assertIn("reason=" + reason + " ", log)
            self.assertIn("elapsed_ms=", log)
            self.assertRegex(r.headers["X-Request-ID"], r"^[0-9a-f]{32}$")
            self.assertIn("request_id=" + r.headers["X-Request-ID"], log)
            for secret in (sid, body["text"], "fake-secret"):
                self.assertNotIn(secret, log + r.text)
            # Verify the failed turn did not consume a revision or leave the session busy.
            retry = await c.post("/api/turn", json=dict(session_id=sid, revision=0, action="skip"))
            self.assertEqual(retry.status_code, 200)
            self.assertEqual(retry.json()["topic"], "pain")
            self.assertEqual(retry.json()["revision"], 1)
            self.assertTrue(all(x is None for x in retry.json()["draft"].values()))

    async def test_extractor_codes(self):
        for code in ("no_key", "bad_key", "bad_model", "busy", "timeout",
                     "unavailable", "bad_answer"):
            with self.subTest(code=code):
                def fail(*args):
                    raise ExtractError(code)
                await self.check_failure(fail, "extractor_" + code)

    async def test_timeout(self):
        async def slow(*args):
            await asyncio.sleep(5)
        await self.check_failure(slow, "timeout", timeout=0.05)

    async def test_unknown_code_redacted(self):
        def fail(*args):
            raise ExtractError("fake-secret")
        await self.check_failure(fail, "unexpected")

    async def test_invalid_proposal(self):
        await self.check_failure(lambda *args: {"intent": "fake-secret"}, "schema_error")

    async def test_import_failure(self):
        def missing(*args):
            raise ModuleNotFoundError("fake-secret")
        await self.check_failure(missing, "import_error")


async def demo():
    def busy(*args):
        raise ExtractError("busy")
    print("Offline demonstration with a simulated busy extractor")
    async with AsyncClient(transport=ASGITransport(app=create_app(busy)), base_url="http://test") as c:
        sid = (await c.post("/api/start")).json()["session_id"]
        r = await c.post("/api/turn", json=dict(session_id=sid, revision=0, text="Good."))
        print("HTTP", r.status_code, "X-Request-ID", r.headers.get("X-Request-ID"))
        print(r.json())


if __name__ == "__main__":
    asyncio.run(demo())
