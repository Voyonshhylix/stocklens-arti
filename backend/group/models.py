from __future__ import annotations

from datetime import datetime, timezone
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, Field


def uid() -> str:
    return uuid4().hex


def timestamp() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class EvidenceCard(BaseModel):
    id: str
    agent: str
    claim: str
    source: str
    source_url: str
    example: bool


class Chart(BaseModel):
    title: str
    labels: list[str]
    values: list[float]
    unit: str


class Delegation(BaseModel):
    agent: str
    question: str = Field(min_length=1, max_length=400)


class Metric(BaseModel):
    label: str
    value: str
    unit: str = ""


class FinancialCard(BaseModel):
    title: str
    period: str
    metrics: list[Metric]


class EventCard(BaseModel):
    title: str
    phase: str
    detail: str


class ResearchTrace(BaseModel):
    skill: str
    knowledge_ids: list[str]
    tools_used: list[str]


class Result(BaseModel):
    summary: str = Field(min_length=1, max_length=1200)
    points: list[str] = Field(default_factory=list, max_length=8)
    evidence: list[EvidenceCard] = Field(default_factory=list)
    refs: list[str] = Field(default_factory=list, max_length=12)
    requests: list[Delegation] = Field(default_factory=list, max_length=2)
    chart: Chart | None = None
    financials: FinancialCard | None = None
    event: EventCard | None = None
    trace: ResearchTrace | None = None
    assumptions: list[str] = Field(default_factory=list, max_length=8)
    invalidations: list[str] = Field(default_factory=list, max_length=8)


class Task(BaseModel):
    id: str = Field(default_factory=uid)
    agent: str
    question: str
    reply_to: str
    depth: int = 0
    round_id: str = ""
    status: Literal["queued", "running", "done", "failed", "blocked"] = "queued"
    attempts: int = 0
    error: str = ""


class Message(BaseModel):
    id: str = Field(default_factory=uid)
    at: str = Field(default_factory=timestamp)
    author: str
    kind: Literal["user", "assignment", "collaboration", "result", "error", "report"]
    text: str
    reply_to: str | None = None
    mentions: list[str] = Field(default_factory=list)
    result: Result | None = None
    report_version: int | None = None


class ResearchReport(BaseModel):
    version: int
    partial: bool
    summary: str
    findings: dict[str, str]
    evidence_ids: list[str]
    assumptions: list[str]
    invalidations: list[str]
    gaps: list[str]
    updated_agents: list[str] = Field(default_factory=list)


class Session(BaseModel):
    id: str = Field(default_factory=uid)
    mode: Literal["demo", "mock", "live"]
    title: str = "NVDA 投研专家群"
    symbol: str = "NVDA"
    messages: list[Message] = Field(default_factory=list)
    tasks: list[Task] = Field(default_factory=list)
    evidence: dict[str, EvidenceCard] = Field(default_factory=dict)
    report: ResearchReport | None = None
    reports: dict[int, ResearchReport] = Field(default_factory=dict)
    version: int = 0
    outputs: dict[str, Result] = Field(default_factory=dict)
    private_notes: dict[str, list[str]] = Field(default_factory=dict)
    simulated_limit: int = Field(default=40, ge=0, le=200)
    simulated_used: int = 0
    fail_once: str | None = None
    fault_fired: bool = False
    status: Literal["ready", "running", "complete", "partial"] = "ready"


class CreateGroup(BaseModel):
    mode: Literal["mock", "live"] = "mock"
    budget: int = Field(default=40, ge=0, le=200)
    fail_agent: str | None = None


class UserMessage(BaseModel):
    text: str = Field(min_length=1, max_length=1800)
    reply_to: str | None = None
