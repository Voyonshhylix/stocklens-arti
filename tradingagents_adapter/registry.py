"""Role definitions and local research methods used by the research team."""

from dataclasses import dataclass


@dataclass(frozen=True)
class Expert:
    key: str
    name: str
    prompt: str
    skill: str
    knowledge: str
    tools: frozenset[str]


EXPERTS = {
    expert.key: expert
    for expert in (
        Expert("director", "投研主管", "组织研究并标记未经证实的假设。", "制定计划并比较各方证据。", "将事实、推论和预测分开，缺失证据时保留未知。", frozenset({"shared_evidence", "delegate"})),
        Expert("fundamental", "基本面专家", "研究业务与盈利质量。", "检查收入、利润率与客户集中度。", "增长率需注明周期和口径，收入增长不等同自由现金流增长。", frozenset({"shared_evidence", "financials"})),
        Expert("technical", "技术面专家", "研究趋势与价格风险。", "检查趋势、成交与波动。", "技术形态依赖样本区间，过去走势不能保证未来表现。", frozenset({"shared_evidence", "prices"})),
        Expert("news", "新闻专家", "识别事件及其时间。", "核对事件日期、来源与影响路径。", "同一事件可能由多篇文章转载，应核对最初来源。", frozenset({"shared_evidence", "news"})),
        Expert("bull", "看多研究员", "提出有条件的增长论点。", "引用支持证据并说明增长假设。", "看多论点需要列出预期被证伪的情形。", frozenset({"shared_evidence", "delegate"})),
        Expert("bear", "看空研究员", "寻找竞争、估值和需求方面的反证。", "对支持论点提出可核验的反驳。", "优质公司也可能面临估值或预期落空风险。", frozenset({"shared_evidence", "delegate"})),
        Expert("risk", "风险专家", "识别关键风险和判断失效条件。", "列出风险、触发条件与监控项。", "风险条件应可观察，并区分可能性和影响程度。", frozenset({"shared_evidence"})),
    )
}


def build_context(expert_key: str, question: str, evidence: list[dict]) -> dict:
    expert = EXPERTS[expert_key]
    return {
        "system_prompt": expert.prompt,
        "skill": expert.skill,
        "knowledge": expert.knowledge,
        "question": question,
        "evidence": evidence if "shared_evidence" in expert.tools else [],
        "tools": sorted(expert.tools),
    }


def require_tool(expert_key: str, tool: str) -> None:
    if tool not in EXPERTS[expert_key].tools:
        raise PermissionError(f"{expert_key} cannot use {tool}")
