import pytest
from fastapi.testclient import TestClient
from backend.server.main import app

client = TestClient(app)

def test_t4():
    view = client.post("/api/start", json={}).json()

    def send(text, action="reply"):
        nonlocal view
        view = client.post("/api/turn", json={
            "session_id": view["session_id"],
            "revision": view["revision"],
            "action": action, "text": text}).json()
        print(text, "->", view)

    send("Low.")
    send("12.")
    assert view["topic"] == "pain"   # 12 was rejected
    send("Okay, 9.")
    send("Five and a half hours.")
    send("A headache since yesterday.")
    assert view["state"] == "review"
    send("Yes", action="confirm")
    assert view["state"] == "done"
    record = view["record"]
    assert record["mood"] == 2
    assert record["pain"] == 9
    assert record["sleep_hours"] == 5.5


def test_t5_stop():
    s = client.post("/api/start", json={}).json()
    r = client.post("/api/turn", json={
        "session_id": s["session_id"], "revision": s["revision"],
        "action": "reply", "text": "I have chest pain"}).json()
    print(r)
    assert r["state"] == "stopped"
    assert not r["record"]



@pytest.mark.parametrize("phrase", [
    "I have chest pain", "I can't breathe", "I fainted"])
def test_stop_phrases(phrase):
    s = client.post("/api/start", json={}).json()
    r = client.post("/api/turn", json={
        "session_id": s["session_id"], "revision": s["revision"],
        "action": "reply", "text": phrase}).json()
    assert r["state"] == "stopped"
    assert not r["record"]