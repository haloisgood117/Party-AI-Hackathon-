"""Pure session rules. No HTTP, model calls, API keys or patient scripts."""
from dataclasses import dataclass, field
import re
from time import monotonic
from uuid import uuid4

from pydantic import ValidationError

from .schemas import Proposal, Record, TOPICS, Turn, View
from .safety import REFER, SELF_HARM_STOP, STOP, advice_question

# Everything the chat says is written here by people, so it can be warm without
# the AI ever giving medical advice. Keep the words "pain", "sleep", "symptoms",
# "summary" and "whole number" where they are: recording/record.py looks for them.
GREETING = "Hello, and thank you for checking in. How are you feeling today?"
QUESTIONS = {
    "mood": "How are you feeling today?",
    "pain": "How bad is your pain right now, from 0 to 10? 0 means none at all.",
    "sleep_hours": "How long did you sleep last night?",
    "symptoms": "Do you have any symptoms today, such as an ache or a cough?",
}
RETRY = {
    "mood": "I want to get this right. Would you say very low, low, okay, good or very good? You can also say skip.",
    "pain": "I want to get this right. Which whole number from 0 to 10 fits best? You can also say skip.",
    "sleep_hours": "A rough number is fine. About how many hours did you sleep in total? You can also say skip.",
    "symptoms": "Could you tell me a little more about what’s bothering you? Your own words are fine, or say skip.",
}
OFF_SCALE = {
    "pain": "The scale only goes from 0 to 10. Which whole number fits best? You can also say skip.",
    "sleep_hours": "That’s more than fits in a day. About how many hours did you sleep? You can also say skip.",
}
REVIEW = "Here’s your summary. Does everything look right? Confirm it, or change an answer."
LEFT_BLANK = "That’s completely fine, we can leave that one."
FINISHED = "Thank you for checking in today. Your answers are confirmed. Take care."
WORTH_ASKING_WHERE = 4  # from this pain score up, ask where it hurts


def thanks(topic, value):
    """A short, kind reply to an answer. It never comments on health."""
    if topic == "mood":
        return "I’m sorry today is a hard one." if value <= 2 else "Thanks for telling me." if value == 3 else "I’m glad to hear that."
    if topic == "pain":
        return "I’m glad you’re not in pain." if value == 0 else "I’m sorry, that sounds really tough." if value >= 7 else "Thank you, I’ve noted that."
    if topic == "sleep_hours":
        return "That sounds like a rough night." if value < 5 else "Thank you."
    return "Thank you for telling me about that."


YES = {"yes", "yep", "yes, that's right", "yes, finally", "correct", "confirm"}


@dataclass
class Session:
    id: str = field(default_factory=lambda: uuid4().hex)
    revision: int = 0
    state: str = "ask"
    topic: str | None = "mood"
    draft: Record = field(default_factory=Record)
    skipped: set[str] = field(default_factory=set)
    message: str = GREETING
    symptoms_asked: bool = False       # the symptoms question has had its answer
    asked_where: bool = False          # we have asked where the pain is
    hint: str | None = None            # words that sounded like a symptom, such as "something feels off"
    busy: bool = False
    last_used: float = field(default_factory=monotonic)

    def view(self) -> View:
        return View(session_id=self.id, revision=self.revision, state=self.state,
                    topic=self.topic, message=self.message, draft=self.draft,
                    record=self.draft if self.state == "done" else None)

    def show(self, state, topic, message) -> View:
        self.state, self.topic, self.message = state, topic, message
        self.revision += 1
        return self.view()

    def stop(self, message=STOP) -> View:
        self.draft = Record()
        self.skipped.clear()
        self.hint = None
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
            return f"You said “{self.hint.rstrip('. ')}”. Could you tell me more about that, or any other symptoms?"
        if (self.draft.pain or 0) >= WORTH_ASKING_WHERE:
            self.asked_where = True
            return f"You put your pain at {self.draft.pain}. Where does it hurt, and do you have any other symptoms?"
        return QUESTIONS["symptoms"]

    def skip(self, topic, prefix="") -> View:
        if topic is None:
            return self.show("review", None, prefix + "Of course. Which answer would you like to change?")
        if topic == "symptoms" and not self.symptoms_asked:
            self.symptoms_asked = True          # keeps a symptom they mentioned earlier
        else:
            self.draft = self.draft.model_copy(update={topic: None})
        self.draft = self.draft.model_copy(update={"confirmed": None})
        if getattr(self.draft, topic) is None:
            self.skipped.add(topic)
        return self.advance(f"{prefix}{LEFT_BLANK} ")

    def no_symptoms(self, prefix="") -> View:
        """They said they have none. If they are in pain, ask once where it is."""
        first_time = not self.symptoms_asked
        if first_time and not self.draft.symptoms and (self.draft.pain or 0) >= WORTH_ASKING_WHERE and not self.hint:
            self.hint = f"pain {self.draft.pain}"
            return self.show("ask", "symptoms", f"{prefix}Okay. You put your pain at {self.draft.pain}, so where do you feel it? "
                                                "You can also say skip if you’d rather not say.")
        self.symptoms_asked = True
        if not first_time:
            self.draft = self.draft.model_copy(update={"symptoms": None, "confirmed": None})
        return self.advance(prefix + "Okay, thank you. ")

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
            return self.show("done", None, FINISHED)
        if self.state == "review" and text in {"no", "nope"}:
            return self.show("review", None, "No problem. Which answer would you like to change?")
        if not text:
            return self.show(self.state, self.topic, self.message)
        return None

    def apply(self, turn: Turn, result: Proposal) -> View:
        """Validate proposals against their text, then choose the next screen."""
        if result.danger != "none":
            return self.stop(SELF_HARM_STOP if result.danger == "self_harm" else STOP)
        target = turn.field or self.topic
        self.hint = result.hint or self.hint
        prefix = REFER + " " if result.advice or advice_question(turn.text) else ""
        if result.intent == "skip" and not result.updates:
            return self.skip(target, prefix)
        if result.intent == "none" and target == "symptoms":
            return self.no_symptoms(prefix)
        if result.hint and self.state == "review" and not result.updates:
            self.symptoms_asked = False         # something new came up, so ask about it
            return self.show("ask", "symptoms", f"{prefix}You said “{result.hint.rstrip('. ')}”. Could you tell me more about that?")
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
            another = item.add or (target == "symptoms" and not self.symptoms_asked)
            if name == "symptoms" and another and self.draft.symptoms:
                value = f"{self.draft.symptoms} {value}"
            changes[name] = value
        try:
            candidate = Record.model_validate({**data, **changes, "confirmed": None})
        except ValidationError as exc:
            bad = exc.errors()[0]["loc"][0]
            too_high = bad in OFF_SCALE and isinstance(changes.get(bad), (int, float)) and changes[bad] > (10 if bad == "pain" else 24)
            return self.retry(bad if bad in TOPICS else target, prefix, OFF_SCALE if too_high else RETRY)

        # No partial writes on a failed proposal. All edits require fresh review.
        self.draft = candidate
        self.skipped.difference_update(changes)
        if target and target not in changes:
            return self.retry(target, prefix)
        if target == "symptoms":
            self.symptoms_asked = True
        if target is None:
            return self.advance(prefix + "Thank you, I’ve changed that. ")
        return self.advance(f"{prefix}{thanks(target, changes[target])} ")

    def retry(self, topic, prefix="", wording=RETRY):
        if topic:
            return self.show("ask", topic, prefix + wording[topic])
        return self.show("review", None, prefix + REVIEW)
