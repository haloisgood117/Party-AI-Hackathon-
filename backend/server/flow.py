"""Pure session rules. No HTTP, model calls, API keys or patient scripts."""
from collections.abc import Callable
from dataclasses import dataclass, field
import re
from time import monotonic
from uuid import uuid4

from pydantic import ValidationError

from .messages import (CHANGED, FINISHED, GREETING, LEFT_BLANK, NEW_PATIENT, NO_SYMPTOMS, OFF_SCALE, QUESTIONS,
                       RETRY, REVIEW, STILL_THERE, UNCHANGED, WELCOME_BACK, WHICH_ONE, calm, pick, thanks)
from .schemas import Correction, Proposal, Record, TOPICS, Turn, View
from .safety import REFER, SELF_HARM_STOP, STOP, advice_question

WORTH_ASKING_WHERE = 4  # from this pain score up, ask where it hurts
SAME = {"yes", "yep", "yeah", "same", "the same", "yes, the same", "still the same", "yes, still the same"}
MOODS = {1: "very low", 2: "low", 3: "okay", 4: "good", 5: "very good"}
YES = {"yes", "yep", "yes, that's right", "yes, finally", "correct", "confirm"}


@dataclass
class Session:
    id: str = field(default_factory=lambda: uuid4().hex)
    revision: int = 0
    state: str = "ask"
    topic: str | None = "mood"
    draft: Record = field(default_factory=Record)
    skipped: set[str] = field(default_factory=set)
    evidence: dict[str, str] = field(default_factory=dict)
    corrections: list[Correction] = field(default_factory=list)
    message: str = GREETING
    symptoms_asked: bool = False       # the symptoms question has had its answer
    asked_where: bool = False          # they said no symptoms, and we asked where the pain is
    hint: str | None = None            # words that sounded like a symptom, such as "something feels off"
    questions: list[str] = field(default_factory=list)  # medical questions for the care team
    patient: str | None = None         # their number, if they gave one
    previous: Record | None = None     # their last confirmed record, if we remember one
    previous_day: str | None = None
    offered: int | float | None = None # last time's value, waiting for a "yes, the same"
    on_done: Callable | None = None    # called with the record once it is confirmed
    busy: bool = False
    last_used: float = field(default_factory=monotonic)

    def _track(self, name, value, quote):
        """Track a validated change before replacing the old draft."""
        old = getattr(self.draft, name)
        if (old is not None or name in self.skipped) and old != value:
            self.corrections.append(Correction(
                field=name, before=old, after=value,
                previous_quote=self.evidence.get(name), quote=quote,
                revision=self.revision + 1,
            ))
        if quote is None:
            self.evidence.pop(name, None)
        else:
            self.evidence[name] = quote

    def view(self) -> View:
        return View(session_id=self.id, revision=self.revision, state=self.state,
                    topic=self.topic, message=self.message, draft=self.draft,
                    record=self.draft if self.state == "done" else None,
                    evidence=self.evidence, corrections=self.corrections,
                    patient=self.patient, questions=self.questions, previous=self.previous, previous_day=self.previous_day)

    def know_patient(self, patient, day, record):
        """Called when the page or the patient gives a number. record is None the first time."""
        self.patient, self.previous_day, self.previous = patient, day, record
        self.offered = None
        if self.revision == 0:
            self.message = (WELCOME_BACK if record else NEW_PATIENT) + QUESTIONS["mood"]

    def greet_patient(self):
        """They typed only their number, so greet them and carry on from the same place."""
        prefix = f"Thanks, patient {self.patient}. {self.say(WELCOME_BACK if self.previous else NEW_PATIENT)}"
        if self.state == "review":
            return self.show("review", None, prefix + REVIEW)
        return self.show("ask", self.topic, prefix + self.question(self.topic))

    def known(self):
        """What Member B's extractor is told: the draft, and the symptom we are asking about from last time."""
        asking = self.topic == "symptoms" and not self.symptoms_asked and not self.draft.symptoms and not self.hint
        context = self.draft.model_dump()
        if asking and self.previous and self.previous.symptoms:
            context["last_symptoms"] = self.previous.symptoms
        return context

    def say(self, options):
        """Choose a line from messages.py. No exclamation marks on a hard day."""
        line = pick(options, self.message)
        hard_day = (self.draft.mood or 3) <= 2 or (self.draft.pain or 0) >= 7
        return calm(line) if hard_day else line

    def show(self, state, topic, message, *, offered=None) -> View:
        # The offer belongs to the displayed revision. A failed turn sends
        # no new view, so a retry can still answer the same question.
        self.offered = offered
        self.state, self.topic, self.message = state, topic, message
        self.revision += 1
        return self.view()

    def stop(self, message: str = STOP) -> View:
        self.draft = Record()
        self.skipped.clear()
        self.evidence.clear()
        self.corrections.clear()
        self.previous = self.previous_day = self.offered = None
        self.patient = self.on_done = None
        self.hint = None
        self.questions.clear()
        return self.show("stopped", None, message)

    def advance(self, prefix="") -> View:
        """Ask the first question that still needs an answer. Symptoms are always asked about."""
        for name in TOPICS:
            if name == "symptoms":
                needed = not self.symptoms_asked
            else:
                needed = getattr(self.draft, name) is None and name not in self.skipped
            if needed:
                return self.show("ask", name, prefix + self.question(name))
        return self.show("review", None, prefix + REVIEW)

    def question(self, name):
        """The symptoms question picks up on what the patient has already said."""
        if name != "symptoms":
            return QUESTIONS[name]
        if self.draft.symptoms:
            return f"You mentioned “{self.draft.symptoms.rstrip('. ')}”. Do you have any other symptoms?"
        if self.hint:
            return f"You said “{self.hint.rstrip('. ')}”. Could you tell me a bit more about that, or any other symptoms?"
        if self.previous and self.previous.symptoms:
            return (f"Last time you mentioned “{self.previous.symptoms.rstrip('. ')}”. Is that still bothering you, "
                    "and do you have any other symptoms?")
        if (self.draft.pain or 0) >= WORTH_ASKING_WHERE:
            return "Where does it hurt, and do you have any other symptoms?"
        return QUESTIONS["symptoms"]

    def skip(self, topic, prefix="") -> View:
        if topic is None:
            return self.show("review", None, prefix + self.say(WHICH_ONE))
        if topic == "symptoms" and not self.symptoms_asked:
            self.symptoms_asked = True          # keeps a symptom they mentioned earlier
        else:
            self._track(topic, None, None)
            self.draft = self.draft.model_copy(update={topic: None})
        self.draft = self.draft.model_copy(update={"confirmed": None})
        if getattr(self.draft, topic) is None:
            self.skipped.add(topic)
        return self.advance(f"{prefix}{self.say(LEFT_BLANK)} ")

    def no_symptoms(self, prefix="") -> View:
        """They said they have none. If they are in pain, ask once where it is."""
        first_time = not self.symptoms_asked
        if first_time and not self.draft.symptoms and (self.draft.pain or 0) >= WORTH_ASKING_WHERE and not self.asked_where:
            self.asked_where = True
            return self.show("ask", "symptoms", f"{prefix}Okay, thanks. And where do you feel the pain? "
                                                "You can also say skip if you’d rather not say.")
        self.symptoms_asked = True
        if not first_time:
            self._track("symptoms", None, None)
            self.draft = self.draft.model_copy(update={"symptoms": None, "confirmed": None})
        return self.advance(f"{prefix}{self.say(NO_SYMPTOMS)} ")

    def look_back(self, target, result, prefix, turn):
        """They compared with last time. Never assume: offer last time's value and let them say yes."""
        before = self.previous
        if not result.refers_back or not before or target is None:
            return None
        if target == "symptoms":
            if self.symptoms_asked or not before.symptoms or self.draft.symptoms:
                return None
            if result.refers_back == "gone":
                return None if result.updates else self.no_symptoms(prefix)
            # A plain "yes" confirms the previous symptom. Keep today's own
            # reply as evidence. Mixed updates go through normal validation.
            if result.updates:
                return None
            self._track("symptoms", before.symptoms, turn.text)
            self.draft = self.draft.model_copy(update={"symptoms": before.symptoms, "confirmed": None})
            self.skipped.discard("symptoms")
            self.symptoms_asked = True
            return self.advance(f"{prefix}{STILL_THERE} ")
        value = getattr(before, target)
        if result.refers_back != "same" or result.updates or value is None:
            return None
        words = {"mood": MOODS.get(value), "pain": f"{value} out of 10", "sleep_hours": f"{value:g} hours"}[target]
        return self.show("ask", target, f"{prefix}Last time you said {words}. Is it about the same today? "
                         "Say yes, or tell me what’s changed.", offered=value)

    def local_action(self, turn: Turn) -> View | None:
        """Return a response for explicit controls, or None to ask B."""
        text = turn.text.casefold().strip().replace("’", "'").rstrip(".!")
        target = turn.field or self.topic
        offered = self.offered
        if offered is not None and turn.action == "reply" and not turn.field:
            if text in SAME:
                self._track(target, offered, turn.text)
                self.skipped.discard(target)
                self.draft = self.draft.model_copy(update={target: offered, "confirmed": None})
                return self.advance(f"{self.say(thanks(target, offered))} ")
            if text in {"no", "nope"}:
                return self.retry(target)
        if turn.action == "edit" and not text and turn.field:
            return self.show("ask", turn.field, QUESTIONS[turn.field])
        if (turn.action == "skip" and not text) or text in {"skip", "skip it", "skip it please"}:
            return self.skip(target)
        clicked = turn.action == "confirm" and not text
        typed = text in YES and turn.action in {"reply", "confirm"}
        if self.state == "review" and not turn.field and (clicked or typed):
            self.draft = self.draft.model_copy(update={"confirmed": "Yes"})
            if self.on_done:
                self.on_done(self.draft)
            return self.show("done", None, self.say(FINISHED))
        if self.state == "review" and text in {"no", "nope"}:
            return self.show("review", None, self.say(WHICH_ONE))
        if not text:
            return self.show(self.state, self.topic, self.message)
        return None

    def _check_symptom_reply(self, text: str, result: Proposal) -> Proposal | None:
        """Ask again if the proposed reason for leaving symptoms empty lacks support."""
        if result.updates:
            # Do not silently discard an update when the proposed intent contradicts it.
            return None if result.intent in {"none", "skip"} else result

        quote = text.strip()
        words = " ".join(quote.casefold().replace("’", "'").split()).rstrip(".!")
        # An unchanged status can coexist with symptoms. Keep only a whole, literal
        # status report. Never turn arbitrary text, questions or advice into evidence.
        if (not self.draft.symptoms and not result.advice and not result.question and not result.hint
                and re.fullmatch(r"(?:nothing new|no changes?|no new symptoms|nothing has changed)(?: today)?", words)):
            return Proposal(intent="answer", advice=False, updates=[
                {"field": "symptoms", "value": quote, "quote": quote}
            ])

        if result.intent == "skip":
            decline = re.fullmatch(
                r"(?:please )?(?:skip(?: it| this(?: one)?)?|pass|(?:i(?:'d)? )?"
                r"(?:rather not|prefer not to)(?: say| answer)?|i (?:don't|do not) want to (?:answer|say))"
                r"(?: please)?",
                words)
            return result if decline and not result.refers_back else None

        if result.intent == "none" or result.refers_back == "gone":
            denied = words in {"no", "nope", "none", "nothing", "no symptoms", "none today",
                               "no symptoms today", "nothing at all", "all clear", "nope, all fine"}
            resolved = (result.refers_back == "gone" and self.known().get("last_symptoms")
                        and re.fullmatch(r"(?:it|that) (?:cleared up|went away|is gone)", words))
            if not (denied or resolved) or result.refers_back == "same":
                return None
        return result

    def apply(self, turn: Turn, result: Proposal) -> View:
        """Validate proposals against their text, then choose the next screen."""
        if result.danger != "none":
            return self.stop(SELF_HARM_STOP if result.danger == "self_harm" else STOP)
        target = turn.field or self.topic
        self.hint = result.hint or self.hint
        prefix = REFER + " " if result.advice or advice_question(turn.text) else ""
        if (result.advice or advice_question(turn.text)) and len(self.questions) < 5:
            self.questions.append(result.question or turn.text)
        if target == "symptoms":
            result = self._check_symptom_reply(turn.text, result)
            if result is None:
                return self.retry(target, prefix)
        back = self.look_back(target, result, prefix, turn)
        if back:
            return back
        if result.intent == "skip" and not result.updates:
            return self.skip(target, prefix)
        if result.intent == "none" and target == "symptoms":
            return self.no_symptoms(prefix)
        if result.hint and self.state == "review" and not result.updates:
            self.symptoms_asked = False         # something new came up, so ask about it
            return self.show("ask", "symptoms", f"{prefix}You said “{result.hint.rstrip('. ')}”. Could you tell me more about that?")
        if target is None and result.intent == "correct" and not result.updates:
            return self.show("review", None, prefix + UNCHANGED)
        if result.intent in {"agree", "clarify"} or not result.updates:
            # A model prediction of agreement is never sufficient consent.
            return self.retry(target, prefix)

        carry_symptom = (
            target == "symptoms" and result.refers_back == "same" and not self.symptoms_asked
            and not self.draft.symptoms and self.previous and self.previous.symptoms
        )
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
            another = item.add or (target == "symptoms" and not self.symptoms_asked)
            if name == "symptoms" and another and self.draft.symptoms:
                value = f"{self.draft.symptoms} {value}"
            elif name == "symptoms" and carry_symptom:
                value = f"{carry_symptom} {value}"
            changes[name] = value
        try:
            candidate = Record.model_validate({**data, **changes, "confirmed": None})
        except ValidationError as exc:
            bad = exc.errors()[0]["loc"][0]
            too_high = bad in OFF_SCALE and isinstance(changes.get(bad), (int, float)) and changes[bad] > (10 if bad == "pain" else 24)
            return self.retry(bad if bad in TOPICS else target, prefix, OFF_SCALE if too_high else RETRY)

        # A repeated value in a review is not a change. Keep its original evidence.
        if target is None:
            changes = {k: v for k, v in changes.items() if v != data[k]}
            if not changes:
                return self.show("review", None, prefix + UNCHANGED)

        # No partial writes on a failed proposal. All edits require fresh review.
        for item in result.updates:
            if item.field not in changes:
                continue
            quote = turn.text if item.field == "symptoms" and carry_symptom else item.quote
            self._track(item.field, getattr(candidate, item.field), quote)
        self.draft = candidate
        self.skipped.difference_update(changes)
        if target and target not in changes:
            return self.retry(target, prefix)
        if target == "symptoms":
            self.symptoms_asked = True
        if target is None:
            return self.advance(f"{prefix}{self.say(CHANGED)} ")
        return self.advance(f"{prefix}{self.say(thanks(target, changes[target]))} ")

    def retry(self, topic, prefix="", wording=RETRY):
        if topic:
            return self.show("ask", topic, prefix + self.say(wording[topic]))
        return self.show("review", None, prefix + REVIEW)
