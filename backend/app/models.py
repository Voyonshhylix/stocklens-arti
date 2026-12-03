"""StockLens 统一数据结构。所有 Agent 输出与报告都遵循这里的模型。"""

from __future__ import annotations

from enum import Enum
from typing import Any, Literal

from pydantic import BaseModel, Field


class AgentStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    FAILED = "failed"
    SKIPPED = "skipped"


class RunStatus(str, Enum):
    PENDING = "pending"
    RUNNING = "running"
    COMPLETED = "completed"
    PARTIAL = "partial"
    FAILED = "failed"


TERMINAL_RUN_STATUSES = {RunStatus.COMPLETED, RunStatus.PARTIAL, RunStatus.FAILED}


class Stance(str, Enum):
    SUPPORT = "support"
    COUNTER = "counter"
    NEUTRAL = "neutral"


class Evidence(BaseModel):
    id: str
    claim: str
    stance: Stance
    source: str
    as_of: str
    url: str = ""
    strength: str = "中"
    source_agent: str = ""


class AgentMessage(BaseModel):
    agent: str
    label: str = ""
    status: AgentStatus
    summary: str = ""
    points: list[str] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    evidence_refs: list[str] = Field(default_factory=list)
    structured: dict[str, Any] = Field(default_factory=dict)
    started_at: str = ""
    finished_at: str = ""
    error: str = ""
    error_code: str = ""
    attempts: int = 0


class AnalyzeRequest(BaseModel):
    symbol: str = Field(..., min_length=1, max_length=12)
    market: Literal["US", "HK", "CN", "OTHER"] = "US"
    as_of: str = ""
    depth: Literal["quick", "standard", "deep"] = "standard"


class ClaimBlock(BaseModel):
    title: str
    detail: str
    evidence_ids: list[str] = Field(default_factory=list)


class RiskItem(BaseModel):
    title: str
    detail: str
    severity: str = "中"
    monitor: str = ""


class Invalidation(BaseModel):
    condition: str
    trigger: str
    impact: str
    horizon: str = "1-2 季度"


class ConfidenceFactor(BaseModel):
    factor: str
    direction: str
    detail: str


class Confidence(BaseModel):
    level: str
    score: float
    reasons: list[ConfidenceFactor] = Field(default_factory=list)
    what_would_change: list[str] = Field(default_factory=list)


class DissentTopic(BaseModel):
    topic: str
    bull_view: str
    bear_view: str
    why_disagree: str


class DataSource(BaseModel):
    name: str
    kind: str
    as_of: str
    note: str = ""


class ReportCoverage(BaseModel):
    synthesized: bool
    completed_agents: int
    total_agents: int
    missing_agents: list[str]
    linked_evidence: int
    sourced_primary_agents: int


class Report(BaseModel):
    run_id: str
    symbol: str
    company_name: str
    market: str
    as_of: str
    generated_at: str
    data_mode: str
    data_cutoff: str
    summary: dict
    business_model: dict
    valuation: dict
    risks: list[RiskItem] = Field(default_factory=list)
    bull_case: list[ClaimBlock] = Field(default_factory=list)
    bear_case: list[ClaimBlock] = Field(default_factory=list)
    evidence: list[Evidence] = Field(default_factory=list)
    invalidation_conditions: list[Invalidation] = Field(default_factory=list)
    confidence: Confidence
    dissent: list[DissentTopic] = Field(default_factory=list)
    data_sources: list[DataSource] = Field(default_factory=list)
    agent_outputs: list[AgentMessage] = Field(default_factory=list)
    coverage: ReportCoverage | None = None


class AnalysisRun(BaseModel):
    run_id: str
    symbol: str
    market: str
    as_of: str
    depth: str
    status: RunStatus
    progress: int = 0
    current_agent: str = ""
    created_at: str
    updated_at: str
    error: str = ""
    data_mode: str = "mock"
    market_data: dict[str, Any] = Field(default_factory=dict)
    agent_outputs: list[AgentMessage] = Field(default_factory=list)
    report: Report | None = None
