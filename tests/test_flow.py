from fastapi.testclient import TestClient
from server.main import app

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