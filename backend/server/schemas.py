"""The shared vocabulary for the browser (C), extractor (B) and API (A)."""
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field

Topic = Literal["mood", "pain", "sleep_hours", "symptoms"]
TOPICS = ("mood", "pain", "sleep_hours", "symptoms")
MAX_REPLY_LENGTH = 1000


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Turn(StrictModel):
    session_id: str
    revision: int = Field(ge=0)
    action: Literal["reply", "edit", "skip", "confirm"] = "reply"
    # The route checks the entire reply for stop phrases before enforcing this limit.
    text: str = Field(default="", description=(
        f"Up to {MAX_REPLY_LENGTH} characters. Emergency stop phrases take priority."
    ))
    field: Topic | None = None


class Start(StrictModel):
    # The patient's number, 4 to 8 digits. Leave it out and nothing is remembered,
    # unless the patient types their number in the chat.
    patient: str | None = Field(default=None, pattern=r"^[0-9]{4,8}$")


class Record(StrictModel):
    # This is the entire workbook record. Zero and None mean different things.
    mood: Annotated[int, Field(ge=1, le=5)] | None = None
    pain: Annotated[int, Field(ge=0, le=10)] | None = None
    sleep_hours: Annotated[float, Field(ge=0, le=24)] | None = None
    symptoms: str | None = None
    confirmed: Literal["Yes"] | None = None

class Correction(StrictModel):
    field: Topic
    before: int | float | str | None
    after: int | float | str | None
    previous_quote: str | None
    quote: str | None
    revision: int
class View(StrictModel):
    session_id: str
    revision: int
    state: Literal["ask", "review", "done", "stopped"]
    topic: Topic | None
    message: str
    draft: Record
    record: Record | None = None
    patient: str | None = None       # the patient number, if we know it
    questions: list[str] = []        # medical questions the patient asked, for the care team
    previous: Record | None = None   # this patient's last confirmed record, if they have one
    previous_day: str | None = None  # when that was, such as "2026-12-28"

    evidence: dict[Topic, str] = Field(
        default_factory=dict
    )

    corrections: list[Correction] = Field(
        default_factory=list
    )

# B proposes values. No proposal can set "confirmed" or write the UI message.
class Update(StrictModel):
    field: Topic
    value: int | float | str
    quote: str = Field(min_length=1)
    add: bool = False  # a symptom on top of those already recorded, not in place of them


class Proposal(StrictModel):
    intent: Literal["answer", "clarify", "skip", "none", "correct", "agree"]  # none: they have no symptoms
    advice: bool
    updates: list[Update] = Field(max_length=4)
    # An emergency said in other words, such as "my chest feels tight". The AI only
    # flags it. The message the patient sees is still fixed text in safety.py.
    danger: Literal["none", "emergency", "self_harm"] = "none"
    # The patient's words if they hint at a symptom without naming it, such as
    # "something feels off". The chat then asks them to say more.
    hint: str | None = Field(default=None, max_length=1000)
    # The medical question itself, in the patient's words, when advice is true.
    question: str | None = Field(default=None, max_length=1000)
    # "same" if they say it is as it was last time, "gone" if an earlier symptom is over.
    refers_back: Literal["same", "gone"] | None = None
