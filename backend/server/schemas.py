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
    text: str = ""
    field: Topic | None = None


class Record(StrictModel):
    # This is the entire workbook record. Zero and None mean different things.
    mood: Annotated[int, Field(ge=1, le=5)] | None = None
    pain: Annotated[int, Field(ge=0, le=10)] | None = None
    sleep_hours: Annotated[float, Field(ge=0, le=24)] | None = None
    symptoms: str | None = None
    confirmed: Literal["Yes"] | None = None


class View(StrictModel):
    session_id: str
    revision: int
    state: Literal["ask", "review", "done", "stopped"]
    topic: Topic | None
    message: str
    draft: Record
    record: Record | None = None


# B proposes values. No proposal can set "confirmed" or write the UI message.
class Update(StrictModel):
    field: Topic
    value: int | float | str
    quote: str = Field(min_length=1)


class Proposal(StrictModel):
    intent: Literal["answer", "clarify", "skip", "correct", "agree"]
    advice: bool
    updates: list[Update] = Field(max_length=4)
