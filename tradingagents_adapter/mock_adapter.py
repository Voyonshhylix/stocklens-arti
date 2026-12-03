"""离线 Mock 分析器。

所有内容均为演示用示例数据，不代表实时行情或真实投资建议。
输出结构与真实 TradingAgents 桥接器完全一致，方便后续无缝切换。
"""

from __future__ import annotations

from datetime import datetime, timezone
from typing import Any

from .base import AGENT_LABELS, AgentContext, BaseAnalysisAdapter
from backend.app.models import AgentMessage, AgentStatus, Evidence, Stance


def _now() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


def sample_profile(symbol: str) -> dict[str, str]:
    key = symbol.strip().upper()
    if key == "NVDA":
        return {
            "company_name": "NVIDIA",
            "core": "数据中心加速计算平台（GPU、网络）与 CUDA 软件生态",
            "moat": "CUDA 开发者生态与软硬件协同带来的高迁移成本",
            "demand": "主要云厂商持续上调 AI 资本开支指引",
            "regulation": "出口管制范围扩大",
            "alternative": "云厂商自研 ASIC 在部分推理场景的替代",
            "margin": "约 70%+（示例值，非实时数据）",
            "valuation": "估值倍数显著高于行业中位数（示例）",
            "customers": "云厂商、AI 实验室与大型企业 IT",
        }
    return {
        "company_name": f"{key}（示例公司）",
        "core": f"{key} 的核心产品与服务构成主要利润来源",
        "moat": "品牌、规模与渠道形成的相对优势（示例）",
        "demand": "下游需求在近期保持韧性（示例）",
        "regulation": "监管或政策变化（示例）",
        "alternative": "替代产品或新进入者（示例）",
        "margin": "毛利率保持稳定（示例值，非实时数据）",
        "valuation": "估值处于行业中位附近（示例）",
        "customers": "直销客户与渠道客户（示例）",
    }


def build_evidence(symbol: str, as_of: str) -> list[Evidence]:
    p = sample_profile(symbol)
    rows = [
        (
            "EV-01",
            f"示例：{p['core']}收入保持增长，是当前最主要的基本面驱动。",
            Stance.SUPPORT,
            "示例财报摘要（Mock）",
            "高",
        ),
        (
            "EV-02",
            f"示例：毛利率 {p['margin']}，体现产品定价能力与生态溢价。",
            Stance.SUPPORT,
            "示例财务比率（Mock）",
            "中",
        ),
        (
            "EV-03",
            "示例：前几大客户收入占比较高，订单节奏变化会放大业绩波动。",
            Stance.COUNTER,
            "示例客户集中度（Mock）",
            "中",
        ),
        (
            "EV-04",
            f"示例：{p['demand']}，需求端仍有支撑。",
            Stance.SUPPORT,
            "示例新闻摘要（Mock）",
            "中",
        ),
        (
            "EV-05",
            f"示例：{p['regulation']}可能限制部分市场的产品销售。",
            Stance.COUNTER,
            "示例新闻摘要（Mock）",
            "高",
        ),
        (
            "EV-06",
            "示例：股价位于长期均线上方，但短期波动率与换手率同步抬升。",
            Stance.NEUTRAL,
            "示例技术指标（Mock）",
            "中",
        ),
        (
            "EV-07",
            f"示例：{p['valuation']}，市场预期已较充分反映。",
            Stance.COUNTER,
            "示例估值快照（Mock）",
            "中",
        ),
        (
            "EV-08",
            f"示例：{p['alternative']}正在获得更多采用。",
            Stance.NEUTRAL,
            "示例行业跟踪（Mock）",
            "低",
        ),
    ]
    return [
        Evidence(
            id=item[0],
            claim=item[1],
            stance=item[2],
            source=item[3],
            as_of=as_of,
            url="",
            strength=item[4],
        )
        for item in rows
    ]


def build_structured(symbol: str, as_of: str) -> dict[str, Any]:
    p = sample_profile(symbol)
    return {
        "company_name": p["company_name"],
        "summary": {
            "stance": "谨慎乐观（示例结论）",
            "one_liner": f"{p['company_name']} 的增长逻辑清晰，但价格已计入较多乐观预期，适合持续跟踪而非单凭结论决策。",
            "three_questions": {
                "business": f"公司靠 {p['core']} 赚钱；护城河主要来自 {p['moat']}。",
                "valuation": f"{p['valuation']}。是否“贵”取决于当前增长能持续多久，而非单一倍数高低。",
                "downside": f"最坏情况是 {p['regulation']} 叠加下游资本开支放缓，收入增速与估值倍数同时下修。",
                "invalidation": "若核心业务连续两个季度增速显著低于预期且管理层下修指引，当前判断应被推翻。",
            },
            "key_takeaways": [
                "增长驱动来自核心业务，而非一次性收益（示例）",
                "看多与看空的分歧集中在增长持续性，而非公司质量",
                "估值与情绪是短期波动的主要来源",
            ],
        },
        "business_model": {
            "model": p["core"],
            "revenue_drivers": [
                "核心产品与平台收入（示例）",
                "配套软件与生态收入（示例）",
                "网络/服务等相关收入（示例）",
            ],
            "moat": p["moat"],
            "customers": p["customers"],
            "margin_note": f"毛利率 {p['margin']}",
            "evidence_ids": ["EV-01", "EV-02"],
        },
        "valuation": {
            "verdict": "偏贵，但需结合增长持续性判断（示例）",
            "method": "相对估值 + 增长持续性情景分析（示例方法）",
            "metrics": [
                {
                    "name": "示例估值倍数",
                    "value": p["valuation"],
                    "peer": "行业中位数",
                    "comment": "高于同业，反映高增长预期",
                },
                {
                    "name": "示例毛利率",
                    "value": p["margin"],
                    "peer": "行业中位区间",
                    "comment": "体现定价权与生态溢价",
                },
                {
                    "name": "示例增长预期",
                    "value": "高个位数至双位数区间（示例）",
                    "peer": "行业平均",
                    "comment": "指引变化是估值的关键变量",
                },
            ],
            "evidence_ids": ["EV-07", "EV-02"],
        },
        "risks": [
            {
                "title": "客户集中度",
                "detail": "示例：少数大客户贡献较高收入，订单节奏变化会放大波动。",
                "severity": "中高",
                "monitor": "季度财报客户集中度披露、主要客户资本开支指引",
            },
            {
                "title": "监管与出口限制",
                "detail": f"示例：{p['regulation']}可能缩小可服务市场。",
                "severity": "高",
                "monitor": "监管公告与出口管制清单更新",
            },
            {
                "title": "估值回撤",
                "detail": "示例：高预期下，增速不及预期会触发估值与盈利双杀。",
                "severity": "中高",
                "monitor": "一致预期变化与远期倍数",
            },
            {
                "title": "替代技术",
                "detail": f"示例：{p['alternative']}可能侵蚀部分场景。",
                "severity": "中",
                "monitor": "云厂商自研芯片进展与推理市场份额",
            },
        ],
        "bull_case": [
            {
                "title": "需求 runway 仍长",
                "detail": f"示例：{p['demand']}，核心业务增长尚未看到明确拐点。",
                "evidence_ids": ["EV-01", "EV-04"],
            },
            {
                "title": "生态壁垒带来定价权",
                "detail": f"示例：{p['moat']}，使毛利率维持在较高区间。",
                "evidence_ids": ["EV-02"],
            },
        ],
        "bear_case": [
            {
                "title": "好消息已被充分定价",
                "detail": f"示例：{p['valuation']}，容错空间有限。",
                "evidence_ids": ["EV-07"],
            },
            {
                "title": "外部约束与客户集中",
                "detail": f"示例：{p['regulation']}叠加客户集中度，可能同时打击收入与估值。",
                "evidence_ids": ["EV-03", "EV-05"],
            },
        ],
        "invalidation_conditions": [
            {
                "condition": "核心业务连续两个季度增速显著低于预期，且管理层下修指引",
                "trigger": "季度财报与电话会指引",
                "impact": "增长叙事失效，需下调估值区间",
                "horizon": "2 个季度",
            },
            {
                "condition": "前两大客户削减相关资本开支或明确转向自研替代",
                "trigger": "客户公告与供应链跟踪",
                "impact": "需求集中度风险兑现",
                "horizon": "1-2 个季度",
            },
            {
                "condition": "核心产品出口限制范围明显扩大",
                "trigger": "监管公告",
                "impact": "可服务市场缩小，长期增长假设需重估",
                "horizon": "即时",
            },
        ],
        "confidence": {
            "level": "中等",
            "score": 0.68,
            "reasons": [
                {
                    "factor": "证据覆盖度",
                    "direction": "正向",
                    "detail": "基本面、新闻、技术三类证据齐全，且看多与看空均给出可核对来源。",
                },
                {
                    "factor": "可复盘性",
                    "direction": "正向",
                    "detail": "关键结论都绑定了推翻条件，便于后续验证。",
                },
                {
                    "factor": "数据时效",
                    "direction": "负向",
                    "detail": "当前为示例快照，未接入实时行情与官方财报。",
                },
                {
                    "factor": "观点分歧",
                    "direction": "负向",
                    "detail": "多空双方对“估值是否已透支增长”存在实质分歧。",
                },
            ],
            "what_would_change": [
                "接入真实行情与财报后重估估值区间",
                "主要客户资本开支指引连续两个季度下修",
                "出口管制范围扩大到核心产品",
            ],
        },
        "dissent": [
            {
                "topic": "估值是否已透支增长",
                "bull_view": "高倍数由长期需求 runway 与生态壁垒支撑。",
                "bear_view": "当前价格已计入近乎完美的执行，容错空间很小。",
                "why_disagree": "双方对增长持续性的假设不同：看多方以需求周期为前提，看空方以资本开支周期为前提。",
            },
            {
                "topic": "客户集中度的性质",
                "bull_view": "大客户集中体现产品竞争力与深度绑定。",
                "bear_view": "集中度意味着单一客户决策即可造成显著波动。",
                "why_disagree": "同一事实被赋予了不同的风险权重，取决于是否相信合同黏性。",
            },
            {
                "topic": "技术趋势的指示意义",
                "bull_view": "趋势向上说明资金仍在流入。",
                "bear_view": "波动率抬升说明预期拥挤，反转风险加大。",
                "why_disagree": "时间尺度不同：趋势信号偏中期，波动率信号偏短期。",
            },
        ],
        "data_sources": [
            {
                "name": "示例财报与财务比率",
                "kind": "mock",
                "as_of": as_of,
                "note": "演示数据，非实时财报",
            },
            {
                "name": "示例新闻与技术快照",
                "kind": "mock",
                "as_of": as_of,
                "note": "演示数据，非实时行情",
            },
        ],
    }


class MockAnalysisAdapter(BaseAnalysisAdapter):
    name = "mock"

    async def analyze(self, agent: str, context: AgentContext) -> AgentMessage:
        p = sample_profile(context.symbol)
        evidence = build_evidence(context.symbol, context.as_of)
        by_id = {item.id: item for item in evidence}

        mapping: dict[str, list[str]] = {
            "fundamental": ["EV-01", "EV-02", "EV-03"],
            "news": ["EV-04", "EV-05"],
            "technical": ["EV-06"],
            "bull_researcher": ["EV-01", "EV-02", "EV-04"],
            "bear_researcher": ["EV-03", "EV-05", "EV-07", "EV-08"],
            "risk_management": ["EV-05", "EV-06", "EV-07"],
            "final_synthesis": ["EV-01", "EV-05", "EV-07"],
        }
        selected = [by_id[item_id] for item_id in mapping.get(agent, [])]

        points: dict[str, list[str]] = {
            "fundamental": [
                f"盈利模式：{p['core']}。",
                f"毛利率：{p['margin']}。",
                "风险点：客户集中度较高，订单节奏会影响季度表现。",
            ],
            "news": [
                f"正向催化：{p['demand']}。",
                f"负向事件：{p['regulation']}。",
                f"替代威胁：{p['alternative']}。",
            ],
            "technical": [
                "示例：价格位于长期均线上方，中期趋势仍偏强。",
                "示例：短期波动率抬升，追高的性价比下降。",
                "示例：成交放量集中在消息日，趋势确认度一般。",
            ],
            "bull_researcher": [
                f"需求端：{p['demand']}，增长尚未看到明确拐点。",
                f"护城河：{p['moat']}。",
                "结论：应把高估值看作对持续增长的定价，而不是单独的风险。",
            ],
            "bear_researcher": [
                f"估值：{p['valuation']}，容错空间有限。",
                f"外部约束：{p['regulation']}。",
                "结论：只要增长稍低于预期，估值回撤幅度可能大于盈利下修幅度。",
            ],
            "risk_management": [
                "建议把“推翻条件”作为持仓检查清单，而不是依赖单次结论。",
                "示例：单一结论不应替代仓位管理与止损纪律。",
                "重点监控：客户资本开支指引、监管公告、远期估值倍数。",
            ],
            "final_synthesis": [
                "公司靠什么赚钱：核心业务与生态收入。",
                "现在贵不贵：相对同业偏贵，关键看增长持续性。",
                "最坏会发生什么：外部约束叠加需求放缓，收入与估值同时下修。",
                "什么会推翻判断：增速连续两季不及预期且指引下修。",
            ],
        }

        selected_points = list(points.get(agent, []))
        if context.depth == "quick":
            selected_points = selected_points[:2]
        elif context.depth == "deep":
            selected_points.append("深度模式：额外检查了分歧来源与推翻条件的颗粒度。")

        if context.market_data:
            selected_points.append(
                "外部数据源已返回数据；报告的数据来源字段会按实际模式标注。"
            )

        timestamp = _now()
        return AgentMessage(
            agent=agent,
            label=AGENT_LABELS.get(agent, agent),
            status=AgentStatus.COMPLETED,
            summary=(
                build_structured(context.symbol, context.as_of)["summary"]["one_liner"]
                if agent == "final_synthesis"
                else f"{AGENT_LABELS.get(agent, agent)}（示例）已完成，结论见要点与证据。"
            ),
            points=selected_points,
            evidence=selected,
            structured=build_structured(context.symbol, context.as_of) if agent == "final_synthesis" else {},
            started_at=timestamp,
            finished_at=timestamp,
        )
