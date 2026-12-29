from typing import Literal

from pydantic import BaseModel, Field


class RunResumeInput(BaseModel):
    action: Literal["information", "approval"]
    answers: dict[str, str] | None = None
    decision: Literal["approved", "rejected"] | None = None
    note: str = Field(default="", max_length=2000)
