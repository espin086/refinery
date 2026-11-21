"""Domain records shared by every layer (docs/dev/CONTRACTS.md section 7)."""

from __future__ import annotations

from datetime import date, datetime
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field

Tier = Literal["model", "private", "vendor", "public"]


class Span(BaseModel):
    model_config = ConfigDict(frozen=True)
    start: int
    end: int
    label: str


class Entity(BaseModel):
    model_config = ConfigDict(frozen=True)
    start: int
    end: int
    type: str
    score: float = 1.0
    detector: str


class Record(BaseModel):
    record_id: str
    dataset_type: str
    schema_version: int = 1
    supplier_id: str
    run_id: str
    source: str
    source_ref: str
    content: dict[str, Any]
    deid: dict[str, Any] | None = None
    labels: dict[str, Any] | None = None
    rights: dict[str, Any] = Field(default_factory=dict)


class Grant(BaseModel):
    grant_id: str
    supplier_id: str
    uses: list[str]
    starts: date
    ends: date | None = None
    agreement_sha256: str
    labeling_tiers: list[str] = Field(default_factory=lambda: ["private"])
    redaction_sites: list[str] = Field(default_factory=lambda: ["internal"])
    outside_raw_review: bool = False
    pooling: bool = False
    revoked: bool = False


class Run(BaseModel):
    run_id: str
    supplier_id: str
    dataset_type: str
    status: str
    created: datetime
    source: str | None = None
    stats: dict[str, Any] = Field(default_factory=dict)


class Judgment(BaseModel):
    record_id: str
    task: str
    value: str
    source: Literal["model", "human"]
    tier: Tier
    model_id: str | None = None
    prompt_version: int | None = None
    annotator: str | None = None
    confidence: float | None = None
    job_id: str
    at: datetime
