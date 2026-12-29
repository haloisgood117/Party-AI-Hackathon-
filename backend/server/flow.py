"""Pure session rules. No HTTP, model calls, API keys or patient scripts."""
from dataclasses import dataclass, field
import re
from time import monotonic
from uuid import uuid4

from pydantic import ValidationError
from .schemas import (
    Correction,
    Proposal,
    Record,
    TOPICS,
    Turn,
    View,
)
from .safety import REFER, SELF_HARM_STOP, STOP, advice_question

QUESTIONS = {
    "mood": "How are you feeling today?",
    "pain": "How bad is your pain from 0 to 10?",
    "sleep_hours": "How many hours did you sleep last night?",
    "symptoms": "Any symptoms you would like to mention?",
}
RETRY = {
    "mood": "Choose very low, low, okay, good, very good, or skip.",
    "pain": "Please give a whole number from 0 to 10, or say skip.",
    "sleep_hours": "Please give a duration from 0 to 24 hours, or say skip.",
    "symptoms": "Describe the symptom in your own words, or say skip.",
}
REVIEW = "Does this summary look right? Confirm or change an answer."
YES = {"yes", "yep", "yes, that's right", "yes, finally", "correct", "confirm"}


@dataclass
class Session:
    id: str = field(default_factory=lambda: uuid4().hex)
    revision: int = 0
    state: str = "ask"
    topic: str | None = "mood"
    draft: Record = field(default_factory=Record)
    skipped: set[str] = field(default_factory=set)
    evidence: dict[str, str] = field(
            default_factory=dict
        )
    corrections: list[Correction] = field(
            default_factory=list
        )
    message: str = QUESTIONS["mood"]
    busy: bool = False
    last_used: float = field(default_factory=monotonic)

    def _track(self, name, value, quote):
        """Preserve evidence and record accepted changes."""

        old = getattr(self.draft, name)

        answered = (
            old is not None
            or name in self.skipped
        )

        # Record changes to previously resolved fields.
        if answered and old != value:

            self.corrections.append(
                Correction(
                    field=name,
                    before=old,
                    after=value,
                    previous_quote=self.evidence.get(name),
                    quote=quote,
                    revision=self.revision + 1,
                )
            )

        # Update the current supporting evidence.
        if quote is None:
            self.evidence.pop(name, None)
        else:
            self.evidence[name] = quote

    def view(self) -> View:
        return View(
            session_id=self.id,
            revision=self.revision,
            state=self.state,
            topic=self.topic,
            message=self.message,
            draft=self.draft,
            record=(
                self.draft
                if self.state == "done"
                else None
            ),
            evidence=self.evidence,
            corrections=self.corrections,
        )
    

    def show(self, state, topic, message) -> View:
        self.state, self.topic, self.message = state, topic, message
        self.revision += 1
        return self.view()

    def stop(self, message: str = STOP) -> View:
        self.draft = Record()
        self.skipped.clear()
        self.evidence.clear()
        self.corrections.clear()

        return self.show(
            "stopped",
            None,
            message,
        )
        
    def advance(self, prefix="") -> View:
        for name in TOPICS:
            if getattr(self.draft, name) is None and name not in self.skipped:
                return self.show("ask", name, prefix + QUESTIONS[name])
        return self.show("review", None, prefix + REVIEW)

    def skip(self, topic, prefix="") -> View:

        if topic is None:
            return self.show(
                "review",
                None,
                prefix + "Choose the answer to change.",
            )

        self._track(topic, None, None)

        self.skipped.add(topic)

        self.draft = self.draft.model_copy(
            update={
                topic: None,
                "confirmed": None,
            }
        )

        return self.advance(prefix)
            
    def local_action(self, turn: Turn) -> View | None:
        """Return a response for explicit controls, or None to ask B."""
        text = turn.text.casefold().strip().replace("’", "'").rstrip(".!")
        target = turn.field or self.topic
        if turn.action == "edit" and not text and turn.field:
            return self.show("ask", turn.field, QUESTIONS[turn.field])
        if (turn.action == "skip" and not text) or text in {"skip", "skip it", "skip it please"}:
            return self.skip(target)
        clicked = turn.action == "confirm" and not text
        typed = text in YES and turn.action in {"reply", "confirm"}
        if self.state == "review" and not turn.field and (clicked or typed):
            self.draft = self.draft.model_copy(update={"confirmed": "Yes"})
            return self.show("done", None, "Check-in confirmed.")
        if self.state == "review" and text in {"no", "nope"}:
            return self.show("review", None, "Which answer should we change?")
        if not text:
            return self.show(self.state, self.topic, self.message)
        return None

    def apply(self, turn: Turn, result: Proposal) -> View:
        """Validate proposals against their text, then choose the next screen."""
        if result.danger != "none":
            return self.stop(SELF_HARM_STOP if result.danger == "self_harm" else STOP)
        target = turn.field or self.topic
        prefix = REFER + " " if result.advice or advice_question(turn.text) else ""
        if result.intent == "skip" and not result.updates:
            return self.skip(target, prefix)
        if result.intent in {"agree", "clarify"} or not result.updates:
            # A model prediction of agreement is never sufficient consent.
            return self.retry(target, prefix)

        data = self.draft.model_dump()
        changes = {}
        for item in result.updates:
            name, value, quote = item.field, item.value, item.quote
            if (name in changes or not quote.strip() or quote not in turn.text
                    or (turn.field is not None and name != turn.field)):
                return self.retry(target, prefix)
            if name == "symptoms" and (value != quote or "?" in quote):
                return self.retry(target, prefix)
            # Reject a model that maps a plain '12.' to 10 or 9, for example.
            if name in {"pain", "sleep_hours"}:
                raw = turn.text.strip()
                if re.fullmatch(r"[+-]?\d+(?:\.\d+)?[.!]?", raw):
                    if float(raw.rstrip(".!")) != value:
                        return self.retry(target, prefix)
            if name == "symptoms" and item.add and self.draft.symptoms:
                value = f"{self.draft.symptoms} {value}"
            changes[name] = value
        try:
            candidate = Record.model_validate({**data, **changes, "confirmed": None})
        except ValidationError as exc:
            bad = exc.errors()[0]["loc"][0]
            return self.retry(bad if bad in TOPICS else target, prefix)
        for item in result.updates:
            self._track(
                item.field,
                getattr(candidate, item.field),
                item.quote,
            )
        # No partial writes on a failed proposal. All edits require fresh review.
        self.draft = candidate
        self.skipped.difference_update(changes)
        if target and target not in changes:
            return self.retry(target, prefix)
        return self.advance(prefix)

    def retry(self, topic, prefix=""):
        if topic:
            return self.show("ask", topic, prefix + RETRY[topic])
        return self.show("review", None, prefix + REVIEW)
