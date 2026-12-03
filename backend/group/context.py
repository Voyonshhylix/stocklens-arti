"""Load the existing role definitions, execute allowed local tools and scope memory."""
from __future__ import annotations

import json
from dataclasses import dataclass
from functools import lru_cache
from pathlib import Path

from backend.app.storage import JsonStore
from tradingagents_adapter.registry import EXPERTS, require_tool

from .models import EvidenceCard, Session

ROOT = Path(__file__).resolve().parent / "library"
@dataclass(frozen=True)
class Profile:
    name: str
    avatar: str
    color: str
    scope: str
    bio: str


PROFILES = {
    "director": Profile("周衡", "ZH", "#a18bfa", "任务拆分、证据比对、报告整合", "主持投研讨论，追踪尚未回答的问题。"),
    "fundamental": Profile("林财", "LC", "#f3b96c", "收入、利润率、现金流、客户集中度", "沿业务驱动因素追踪财务兑现。"),
    "technical": Profile("陈图", "CT", "#6cbff3", "价格区间、趋势、成交、波动", "用区间和价格路径说明市场风险。"),
    "news": Profile("许闻", "XW", "#e58bc2", "公告、披露、交付与来源核对", "把事件时间与证据时间放在同一条时间线上。"),
    "bull": Profile("顾远", "GY", "#6bddab", "需求增长、竞争优势、情景假设", "提出增长观点并说明成立的条件。"),
    "bear": Profile("沈砺", "SL", "#ef8c86", "替代竞争、预期、估值与反证", "用可观察的反事实挑战投资主张。"),
    "risk": Profile("程慎", "CS", "#e1cf76", "情景风险、监控指标、推翻条件", "将已公开的证据对应到可跟踪的风险条件。"),
}
SPECIAL_TOOLS = {"fundamental": "financials", "technical": "prices", "news": "news"}


class AgentRegistry:
    def get(self, key: str):
        return EXPERTS[key]

    def roster(self) -> list[dict]:
        return [self.public_profile(key) for key in EXPERTS]

    def public_profile(self, key: str) -> dict:
        role = self.get(key)
        profile = PROFILES[key]
        content = read_role(key)
        return {
            "id": key, "name": profile.name, "avatar": profile.avatar, "color": profile.color,
            "role": role.name, "scope": profile.scope, "bio": profile.bio, "tools": sorted(role.tools),
            "skills": SkillLoader().list(key),
            "library": [{"title": role.name + "研究资料", "url": f"/api/groups/library/{key}",
                         "passages": len(content["knowledge"])}],
        }


@lru_cache
def read_role(key: str) -> dict:
    if key not in EXPERTS:
        raise KeyError(key)
    return json.loads((ROOT / f"{key}.json").read_text(encoding="utf-8"))


class SkillLoader:
    def list(self, key: str) -> list[dict]:
        data = read_role(key)
        return [
            {"name": EXPERTS[key].skill, "checklist": list(data["checklist"])},
            *[{"name": item["name"], "checklist": list(item["checklist"])} for item in data.get("skills", [])],
        ]

    def load(self, key: str, question: str = "") -> dict:
        skills = self.list(key)
        for item, public_skill in zip(read_role(key).get("skills", []), skills[1:]):
            if any(term in question.casefold() for term in item["keywords"]):
                return public_skill
        return skills[0]


class KnowledgeRetriever:
    def retrieve(self, key: str, question: str) -> list[dict]:
        passages = read_role(key)["knowledge"]
        ranked = sorted(
            passages, key=lambda item: -sum(term in question.lower() for term in item["keywords"])
        )
        return [dict(item, source=f"/api/groups/library/{key}#{item['id']}") for item in ranked[:2]]


class SharedEvidenceStore:
    def read(self, group: Session, agent: str) -> list[EvidenceCard]:
        require_tool(agent, "shared_evidence")
        return list(group.evidence.values())[-24:]

    def publish(self, group: Session, agent: str, cards: list[EvidenceCard]) -> None:
        require_tool(agent, "shared_evidence")
        group.evidence.update({card.id: card for card in cards if card.agent == agent})


class SessionMemory:
    def __init__(self, store: JsonStore):
        self.store = store
        self.directory = store.root / "groups"
        self.directory.mkdir(parents=True, exist_ok=True)

    def load(self, session_id: str) -> Session | None:
        path = self.store._target(self.directory, session_id)
        data = self.store._read(path) if path else None
        return Session.model_validate(data) if data else None

    def save(self, group: Session) -> None:
        path = self.store._target(self.directory, group.id)
        if path is None:
            raise ValueError("Invalid group ID")
        self.store._write(path, group.model_dump(mode="json"))

    def read_private(self, group: Session, agent: str) -> list[str]:
        return group.private_notes.get(agent, [])[-3:]

    def remember(self, group: Session, agent: str, question: str) -> None:
        group.private_notes[agent] = [*self.read_private(group, agent), question][-3:]


class LocalTools:
    def execute(self, key: str, tool: str) -> dict:
        require_tool(key, tool)
        if SPECIAL_TOOLS.get(key) != tool:
            raise ValueError("No data adapter for tool")
        return read_role(key)["sample"]
