"""The shared vocabulary for the browser (C), extractor (B) and API (A)."""
from typing import Annotated, Literal
from pydantic import BaseModel, ConfigDict, Field

Topic = Literal["mood", "pain", "sleep_hours", "symptoms"]
TOPICS = ("mood", "pain", "sleep_hours", "symptoms")


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid", strict=True, allow_inf_nan=False)


class Turn(StrictModel):
    session_id: str
    revision: int = Field(ge=0)
    action: Literal["reply", "edit", "skip", "confirm"] = "reply"
    text: str = Field(default="", max_length=1000)
    field: Topic | None = None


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
    intent: Literal["answer", "clarify", "skip", "correct", "agree"]
    advice: bool
    updates: list[Update] = Field(max_length=4)
    # An emergency said in other words, such as "my chest feels tight". The AI only
    # flags it. The message the patient sees is still fixed text in safety.py.
    danger: Literal["none", "emergency", "self_harm"] = "none"
