"""Run with one Uvicorn worker. Storage is temporary and local to this process."""
import asyncio
import inspect
from pathlib import Path
from time import monotonic

from fastapi import FastAPI, HTTPException
from fastapi.responses import FileResponse, JSONResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from . import history
from .flow import Session
from .patient_id import find_patient_id
from .safety import NOTICE, must_stop
from .schemas import Proposal, Record, Start, Turn, View

WEB = Path(__file__).resolve().parents[1] / "web"


def team_extract(topic, text, draft):
    # B owns this module. Lazy import lets Start and the stop rule work offline.
    from .extract import extract
    return extract(topic, text, draft)


def remember(session, patient):
    """Give the session this patient's last record, and save the new one when it is confirmed."""
    day, record = history.last(patient) or (None, None)
    session.know_patient(patient, day, record and Record.model_validate(record))
    session.on_done = lambda record: history.save(patient, record.model_dump())


async def propose(extractor, topic, text, draft):
    # A synchronous client must not block the server while waiting on a model.
    result = await run_in_threadpool(extractor, topic, text, draft)
    if inspect.isawaitable(result):
        result = await result
    if isinstance(result, Proposal):
        result = result.model_dump()
    return Proposal.model_validate(result)


def create_app(extractor=team_extract, *, practice=False, timeout=15.0):
    mode = "PRACTICE ONLY - rules, no AI" if practice else "Team integration"
    app = FastAPI(title=f"Project 4 | {mode}", description=NOTICE)
    sessions: dict[str, Session] = {}

    @app.post("/api/start", response_model=View)
    async def start(body: Start | None = None):
        """Always create an isolated session. Drop old, idle sessions."""
        now = monotonic()
        for key, old in list(sessions.items()):
            if not old.busy and now - old.last_used > 3600:
                del sessions[key]
        session = Session()
        if body and body.patient:
            remember(session, body.patient)
        sessions[session.id] = session
        return session.view()

    @app.post("/api/forget")
    async def forget(body: Start):
        """Delete everything remembered about a patient."""
        if body.patient:
            history.forget(body.patient)
        return {"forgotten": True}

    def conflict(session):
        # C should render this latest view instead of resending a stale action.
        return JSONResponse(status_code=409, content=session.view().model_dump())

    @app.post("/api/turn", response_model=View)
    async def turn(body: Turn):
        session = sessions.get(body.session_id)
        if session is None:
            raise HTTPException(404, "Session unavailable. Start a new check-in.")
        session.last_used = monotonic()
        if session.state in {"done", "stopped"}:
            return conflict(session)

        # For every active turn, even during a pending model call or an edit.
        if must_stop(body.text):
            return session.stop()
        if body.revision != session.revision or session.busy:
            return conflict(session)
        patient, nothing_else = find_patient_id(session.topic, body.text)
        if patient:
            remember(session, patient)
            if nothing_else:
                return session.greet_patient()
        direct = session.local_action(body)
        if direct is not None:
            return direct

        session.busy = True
        topic = body.field or session.topic or "review"
        try:
            result = await asyncio.wait_for(
                propose(extractor, topic, body.text, session.known()),
                timeout=timeout,
            )
        except Exception:
            # Avoid leaking patient text, secrets or provider internals to the UI.
            if session.revision != body.revision:
                return conflict(session)
            raise HTTPException(503, "Extraction unavailable. Retry or skip this question.") from None
        finally:
            session.busy = False
        # A stop may have arrived while the extractor was running.
        if session.revision != body.revision:
            return conflict(session)
        return session.apply(body, result)

    @app.get("/", include_in_schema=False)
    async def home():
        if (WEB / "index.html").is_file() and not practice:
            return FileResponse(WEB / "index.html")
        return {"mode": mode, "notice": NOTICE, "open": "/docs"}

    if WEB.is_dir():
        app.mount("/static", StaticFiles(directory=WEB), name="static")
    return app


app = create_app()
