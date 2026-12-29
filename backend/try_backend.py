"""A local terminal client for checking the two endpoints. Uses no AI key itself.

Run: python try_backend.py         (port 8000)
     python try_backend.py 8001    (any other port)
"""
import sys
import httpx

PORT = sys.argv[1] if len(sys.argv) > 1 else "8000"
BASE = f"http://127.0.0.1:{PORT}"


def post(route, payload):
    response = httpx.post(BASE + route, json=payload, trust_env=False, timeout=25)
    if response.status_code == 409:
        print("This turn was stale or the session is busy. Showing the server's latest view.")
    else:
        response.raise_for_status()
    return response.json()


def run():
    info = httpx.get(BASE + "/openapi.json", trust_env=False, timeout=10).json()["info"]
    print(info["title"])
    print(info["description"])
    print("For a fictional session use /skip, /edit pain, /confirm or /quit.")
    current = post("/api/start", {})
    while True:
        print(f"\nrevision {current['revision']} | {current['state']} | {current['topic'] or '-'}")
        print(current["message"])
        if current["state"] == "stopped":
            break
        print("Draft:", current["draft"])
        if current["state"] == "done":
            print("Final record:", current["record"])
            break
        text = input("> ").strip()
        if text == "/quit":
            break
        if not text:
            continue
        body = {"session_id":current["session_id"], "revision":current["revision"],
                "action":"reply", "text":text}
        if text in ("/skip","/confirm"):
            body.update(action=text[1:], text="")
        elif text.startswith("/edit ") and text[6:] in ("mood","pain","sleep_hours","symptoms"):
            body.update(action="edit", field=text[6:], text="")
        try:
            current = post("/api/turn", body)
        except httpx.HTTPStatusError as exc:
            if exc.response.status_code != 503:
                raise
            print("Extractor unavailable. Check Member B's integration or use the standalone practice server.")


if __name__ == "__main__":
    try:
        run()
    except httpx.HTTPError as exc:
        print(f"Check the server at {BASE}/docs and restart this client.", exc)
        sys.exit(1)
    except (EOFError, KeyboardInterrupt):
        pass
