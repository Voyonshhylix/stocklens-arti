"""把结构化报告渲染为可离线打开的 HTML 文件。"""

from __future__ import annotations

import html
from typing import Any

from ..app.models import Report

_STYLE = """
:root{--bg:#0b0e13;--panel:#121720;--line:#26303d;--text:#e8edf3;--muted:#93a1b1;
--accent:#f2c14e;--risk:#ef5b5b;--good:#4ec98a;}
*{box-sizing:border-box}
body{margin:0;background:var(--bg);color:var(--text);font:14px/1.7 -apple-system,BlinkMacSystemFont,"Segoe UI",sans-serif}
.wrap{max-width:1060px;margin:0 auto;padding:36px 24px 72px}
h1{font-size:28px;margin:0 0 4px}h2{font-size:17px;margin:0 0 14px;padding-left:10px;border-left:3px solid var(--accent)}
h3{font-size:14px;margin:0 0 6px;color:var(--accent)}
.meta{color:var(--muted);font-size:13px;margin-bottom:22px}
.badge{display:inline-block;border:1px solid var(--line);border-radius:3px;padding:2px 8px;margin-right:8px;color:var(--accent)}
.note{border:1px solid #6b5423;background:#241d0d;color:#f0d78c;padding:10px 14px;margin:16px 0;font-size:13px}
section{background:var(--panel);border:1px solid var(--line);margin:18px 0;padding:20px}
.grid{display:grid;grid-template-columns:repeat(auto-fit,minmax(220px,1fr));gap:12px}
.card{border:1px solid var(--line);padding:12px 14px;background:#0f141b}
.q{font-size:12px;color:var(--muted);text-transform:uppercase;letter-spacing:.06em}
table{width:100%;border-collapse:collapse;font-size:13px}
th,td{border-bottom:1px solid var(--line);padding:8px 10px;text-align:left;vertical-align:top}
th{color:var(--muted);font-weight:500}
.support{color:var(--good)}.counter{color:var(--risk)}.neutral{color:var(--muted)}
.two{display:grid;grid-template-columns:1fr 1fr;gap:18px}
@media(max-width:720px){.two{grid-template-columns:1fr}}
ul{margin:6px 0 0;padding-left:18px}li{margin:4px 0}
details{border-top:1px solid var(--line);padding:8px 0}summary{cursor:pointer;color:var(--muted)}
.footer{color:var(--muted);font-size:12px;margin-top:28px}
"""


def _e(value: Any) -> str:
    return html.escape(str(value if value is not None else ""))


def _list(items: Any) -> str:
    if not isinstance(items, list) or not items:
        return "<p class='q'>暂无记录</p>"
    return "<ul>" + "".join(f"<li>{_e(item)}</li>" for item in items) + "</ul>"


def _stance_class(stance: Any) -> str:
    value = str(getattr(stance, "value", stance)).lower()
    return value if value in {"support", "counter", "neutral"} else "neutral"


def render_report_html(report: Report) -> str:
    parts: list[str] = []
    parts.append(
        "<!doctype html><html lang='zh-CN'><head><meta charset='utf-8'>"
        "<meta name='viewport' content='width=device-width,initial-scale=1'>"
        f"<title>StockLens 研究报告 - {_e(report.symbol)}</title>"
        f"<style>{_STYLE}</style></head><body><div class='wrap'>"
    )

    parts.append(
        f"<h1>{_e(report.company_name)} <span style='color:var(--accent)'>({_e(report.symbol)})</span></h1>"
        f"<div class='meta'><span class='badge'>{_e(report.market)}</span>"
        f"<span class='badge'>数据模式 {_e(report.data_mode)}</span>"
        f"<span>分析日期 {_e(report.as_of)}</span> · "
        f"<span>数据截止 {_e(report.data_cutoff)}</span> · "
        f"<span>生成于 {_e(report.generated_at)}</span></div>"
    )
    parts.append(
        "<div class='note'>本报告用于研究与复盘，不构成投资建议。"
        "若数据模式为 mock / mock_fallback，所有数字与事件均为示例，未接入真实行情或官方财报。</div>"
    )
    if report.coverage and not report.coverage.synthesized:
        parts.append(
            "<div class='note'><strong>部分结果 · 尚未形成综合判断</strong>"
            f"<p>已完成 {report.coverage.completed_agents}/{report.coverage.total_agents} 个角色。"
            f"已取得 {report.coverage.linked_evidence} 条原文链接。</p>"
            f"{_list(report.coverage.missing_agents)}</div>"
        )

    summary = report.summary if isinstance(report.summary, dict) else {}
    questions = summary.get("three_questions") or {}
    parts.append("<section><h2>总结判断</h2>")
    parts.append(f"<h3>{_e(summary.get('stance', '待验证'))}</h3>")
    parts.append(f"<p>{_e(summary.get('one_liner', ''))}</p>")
    evidence_ids = set(summary.get("evidence_ids", []))
    if evidence_ids:
        parts.append("<p>引用 " + " ".join(
            f"<a href='#evidence-{_e(item.id)}'>{_e(item.id)}</a>"
            for item in report.evidence if item.id in evidence_ids
        ) + "</p>")
    parts.append("<div class='grid'>")
    for key, label in (
        ("business", "这家公司靠什么赚钱？"),
        ("valuation", "现在贵不贵？"),
        ("downside", "最坏可能发生什么？"),
        ("invalidation", "什么情况会推翻判断？"),
    ):
        parts.append(
            f"<div class='card'><div class='q'>{_e(label)}</div>"
            f"<div>{_e(questions.get(key, '待补充'))}</div></div>"
        )
    parts.append("</div>")
    parts.append(_list(summary.get("key_takeaways", [])))
    parts.append("</section>")

    business = report.business_model if isinstance(report.business_model, dict) else {}
    parts.append("<section><h2>公司盈利模式</h2>")
    parts.append(f"<p>{_e(business.get('model', '待补充'))}</p>")
    parts.append("<div class='two'><div>")
    parts.append("<h3>收入驱动</h3>" + _list(business.get("revenue_drivers", [])))
    parts.append("</div><div>")
    parts.append(f"<h3>护城河</h3><p>{_e(business.get('moat', '待补充'))}</p>")
    parts.append(f"<h3>客户结构</h3><p>{_e(business.get('customers', '待补充'))}</p>")
    parts.append(f"<h3>毛利</h3><p>{_e(business.get('margin_note', '待补充'))}</p>")
    parts.append("</div></div></section>")

    valuation = report.valuation if isinstance(report.valuation, dict) else {}
    parts.append("<section><h2>当前估值</h2>")
    parts.append(
        f"<p><strong>{_e(valuation.get('verdict', '待补充'))}</strong> · "
        f"方法：{_e(valuation.get('method', '待补充'))}</p>"
    )
    metrics = valuation.get("metrics", [])
    if isinstance(metrics, list) and metrics:
        parts.append(
            "<table><thead><tr><th>指标</th><th>数值</th><th>参照</th><th>说明</th></tr></thead><tbody>"
        )
        for item in metrics:
            if not isinstance(item, dict):
                continue
            parts.append(
                "<tr>"
                f"<td>{_e(item.get('name'))}</td><td>{_e(item.get('value'))}</td>"
                f"<td>{_e(item.get('peer'))}</td><td>{_e(item.get('comment'))}</td>"
                "</tr>"
            )
        parts.append("</tbody></table>")
    parts.append("</section>")

    parts.append("<section><h2>支持证据与反方证据</h2>")
    parts.append(
        "<table><thead><tr><th>编号</th><th>立场</th><th>证据陈述</th><th>来源</th><th>强度</th><th>日期</th></tr></thead><tbody>"
    )
    labels = {"support": "支持", "counter": "反方", "neutral": "中性"}
    for item in report.evidence:
        klass = _stance_class(item.stance)
        source = _e(item.source)
        if item.url.startswith(("https://", "http://")):
            source = f"<a href='{_e(item.url)}' rel='noopener noreferrer'>{source}</a>"
        parts.append(
            f"<tr id='evidence-{_e(item.id)}'>"
            f"<td>{_e(item.id)}</td>"
            f"<td class='{klass}'>{_e(labels.get(klass, '中性'))}</td>"
            f"<td>{_e(item.claim)}</td>"
            f"<td>{source}</td>"
            f"<td>{_e(item.strength)}</td>"
            f"<td>{_e(item.as_of)}</td>"
            "</tr>"
        )
    parts.append("</tbody></table></section>")

    parts.append("<section><h2>多空观点与分歧原因</h2><div class='two'><div>")
    parts.append("<h3>看多观点</h3>")
    for item in report.bull_case:
        parts.append(
            f"<div class='card'><strong>{_e(item.title)}</strong>"
            f"<p>{_e(item.detail)}</p>"
            f"<div class='q'>证据 {_e(', '.join(item.evidence_ids))}</div></div>"
        )
    parts.append("</div><div>")
    parts.append("<h3>看空观点</h3>")
    for item in report.bear_case:
        parts.append(
            f"<div class='card'><strong>{_e(item.title)}</strong>"
            f"<p>{_e(item.detail)}</p>"
            f"<div class='q'>证据 {_e(', '.join(item.evidence_ids))}</div></div>"
        )
    parts.append("</div></div>")
    for topic in report.dissent:
        parts.append(
            "<div class='card' style='margin-top:12px'>"
            f"<strong>分歧：{_e(topic.topic)}</strong>"
            f"<p><span class='support'>看多：</span>{_e(topic.bull_view)}</p>"
            f"<p><span class='counter'>看空：</span>{_e(topic.bear_view)}</p>"
            f"<p class='q'>原因：{_e(topic.why_disagree)}</p></div>"
        )
    parts.append("</section>")

    parts.append("<section><h2>什么情况会推翻当前判断</h2>")
    parts.append(
        "<table><thead><tr><th>推翻条件</th><th>监控触发</th><th>对判断的影响</th><th>时间窗</th></tr></thead><tbody>"
    )
    for item in report.invalidation_conditions:
        parts.append(
            "<tr>"
            f"<td>{_e(item.condition)}</td><td>{_e(item.trigger)}</td>"
            f"<td>{_e(item.impact)}</td><td>{_e(item.horizon)}</td>"
            "</tr>"
        )
    parts.append("</tbody></table></section>")

    parts.append("<section><h2>主要风险</h2>")
    parts.append(
        "<table><thead><tr><th>风险</th><th>级别</th><th>说明</th><th>监控指标</th></tr></thead><tbody>"
    )
    for item in report.risks:
        parts.append(
            "<tr>"
            f"<td>{_e(item.title)}</td><td class='counter'>{_e(item.severity)}</td>"
            f"<td>{_e(item.detail)}</td><td>{_e(item.monitor)}</td>"
            "</tr>"
        )
    parts.append("</tbody></table></section>")

    conf = report.confidence
    parts.append("<section><h2>置信度解释</h2>")
    parts.append(
        f"<h3>{_e(conf.level)}（{_e(f'{conf.score:.0%}')}）</h3>"
        "<table><thead><tr><th>因素</th><th>方向</th><th>说明</th></tr></thead><tbody>"
    )
    for item in conf.reasons:
        klass = "support" if item.direction == "正向" else "counter"
        parts.append(
            "<tr>"
            f"<td>{_e(item.factor)}</td>"
            f"<td class='{klass}'>{_e(item.direction)}</td>"
            f"<td>{_e(item.detail)}</td>"
            "</tr>"
        )
    parts.append("</tbody></table>")
    parts.append("<h3 style='margin-top:14px'>哪些信息会改变置信度</h3>")
    parts.append(_list(conf.what_would_change))
    parts.append("</section>")

    parts.append("<section><h2>数据来源与时间</h2>")
    parts.append(
        "<table><thead><tr><th>来源</th><th>类型</th><th>时间</th><th>备注</th></tr></thead><tbody>"
    )
    for item in report.data_sources:
        parts.append(
            "<tr>"
            f"<td>{_e(item.name)}</td><td>{_e(item.kind)}</td>"
            f"<td>{_e(item.as_of)}</td><td>{_e(item.note)}</td>"
            "</tr>"
        )
    parts.append("</tbody></table></section>")

    parts.append("<section><h2>Agent 执行记录</h2>")
    for item in report.agent_outputs:
        parts.append(
            "<details><summary>"
            f"{_e(item.label or item.agent)} · {_e(item.status.value)}"
            "</summary>"
            f"<p>{_e(item.summary)}</p>" + _list(item.points) + "</details>"
        )
    parts.append("</section>")

    parts.append(
        f"<div class='footer'>StockLens · runId {_e(report.run_id)} · "
        "结构化研究报告（可解释 / 可反驳 / 可复盘）</div></div></body></html>"
    )
    return "".join(parts)
