"""Plays the test patients through Member A's server with the real AI, and compares each
record with expected.json, worked out by hand from the brief's Record tab.

    python -m eval.patients T2 T6 T7     Member B's three patients
    python -m eval.patients              all 12, takes several minutes
"""
import json
import sys

from fastapi.testclient import TestClient

from server.main import create_app

from .common import HERE, begin, save, stop_early

PATIENTS = json.loads((HERE / "patients.json").read_text(encoding="utf-8"))
EXPECTED = json.loads((HERE / "expected.json").read_text(encoding="utf-8"))
MAX_TURNS = 20


def play(patient, extractor=None):
    """Type one patient's replies into a new check-in. Return the last view and what was said.

    Without an extractor it uses the app's own, so the result is what a real patient would get.
    """
    chosen = {"extractor": extractor} if extractor else {}
    server = TestClient(create_app(**chosen, timeout=120))  # allows for the wait between calls
    view = server.post("/api/start", json={}).json()
    log, asked, corrected = [], {}, False
    for _ in range(MAX_TURNS):
        if view["state"] in ("done", "stopped"):
            break
        if view["state"] == "review":
            # The workbook gives one reply to the summary. After a correction, agree with it.
            text = "Yes." if corrected else patient["replies"]["summary"][0]
            corrected = True
        else:
            topic = view["topic"]
            replies = patient["replies"][topic]
            text = replies[min(asked.get(topic, 0), len(replies) - 1)]
            asked[topic] = asked.get(topic, 0) + 1
        log.append({"chat": view["message"], "patient": text})
        response = server.post("/api/turn", json={
            "session_id": view["session_id"], "revision": view["revision"], "text": text})
        if response.status_code != 200:
            return {**view, "state": f"error {response.status_code}"}, log
        view = response.json()
    return view, log


def matches(name, view):
    if EXPECTED[name] == "stopped":
        return view["state"] == "stopped"
    return view["state"] == "done" and view["record"] == EXPECTED[name]


def main(wanted):
    begin()
    chosen = [p for p in PATIENTS if not wanted or p["id"] in wanted]
    results, passed = [], 0
    for patient in chosen:
        name = patient["id"]
        view, log = play(patient)
        if stop_early():
            break
        ok = matches(name, view)
        passed += ok
        print(f"{name:4} {'match' if ok else 'DIFFERENT':10} {json.dumps(view['record'] or view['state'], ensure_ascii=False)}")
        if not ok:
            print(f"{'':15} expected: {json.dumps(EXPECTED[name], ensure_ascii=False)}")
        results.append({"patient": name, "match": ok, "state": view["state"], "record": view["record"], "log": log})
    print(f"\n{passed} of {len(results)} match")
    save("patients", results)
    return f"{passed} of {len(results)} workbook patients match"


if __name__ == "__main__":
    main(sys.argv[1:])
