"""Load the existing role definitions, execute allowed local tools and scope memory."""
from __future__ import annotations

import json
from functools import lru_cache
from pathlib import Path

from backend.app.storage import JsonStore
from tradingagents_adapter.registry import EXPERTS, require_tool

from .models import EvidenceCard, Session

ROOT = Path(__file__).resolve().parent / "library"
PROFILES = {
    "director": ("周衡", "ZH", "#a18bfa"),
    "fundamental": ("林财", "LC", "#f3b96c"),
    "technical": ("陈图", "CT", "#6cbff3"),
    "news": ("许闻", "XW", "#e58bc2"),
    "bull": ("顾远", "GY", "#6bddab"),
    "bear": ("沈砺", "SL", "#ef8c86"),
    "risk": ("程慎", "CS", "#e1cf76"),
}
SPECIAL_TOOLS = {"fundamental": "financials", "technical": "prices", "news": "news"}


class AgentRegistry:
    def get(self, key: str):
        return EXPERTS[key]

    def roster(self) -> list[dict]:
        return [
            {"id": key, "name": PROFILES[key][0], "avatar": PROFILES[key][1],
             "color": PROFILES[key][2], "role": role.name, "tools": sorted(role.tools)}
            for key, role in EXPERTS.items()
        ]


@lru_cache
def read_role(key: str) -> dict:
    if key not in EXPERTS:
        raise KeyError(key)
    return json.loads((ROOT / f"{key}.json").read_text(encoding="utf-8"))


class SkillLoader:
    def load(self, key: str) -> dict:
        role = EXPERTS[key]
        data = read_role(key)
        return {"name": role.skill, "checklist": list(data["checklist"])}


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
