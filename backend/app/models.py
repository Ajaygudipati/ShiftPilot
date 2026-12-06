from pydantic import BaseModel, Field


class AnalystInput(BaseModel):
    alias: str = Field(min_length=1, max_length=80)
    name: str = Field(default="", max_length=120)
    status: str = "available"


class GenerateRequest(BaseModel):
    date: str | None = None
    shift: str
    analysts: list[AnalystInput] = Field(default_factory=list)
    primary_sanity: str
    secondary_sanity: str | None = None
    poc: str | None = None
    boc: str | None = None
    boc1: str | None = None
    shift_lead: str | None = None
    lead_works_sanity: bool = False
    weekly_history: dict[str, list[str]] = Field(default_factory=dict)
    history_verified: bool = False
    allow_weekly_override: bool = False
    allocation_round: int = Field(default=0, ge=0, le=1000000)
