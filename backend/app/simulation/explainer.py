"""AI explanation engine with deterministic rule-based fallback and optional Gemini API."""

import json
import os
from typing import Any
import httpx

from ..schemas import (
    DependencyEdge,
    ExplanationOutput,
    ImpactMetrics,
    PropagationEvent,
    RecoveryResult,
    RecoveryStrategyName,
    ServiceNode,
)
from .graph_engine import build_nx_graph, get_downstream_impact_count


def _build_deterministic_explanation(
    network_name: str,
    nodes: list[ServiceNode],
    edges: list[DependencyEdge],
    initial_failed_nodes: list[str],
    event_log: list[PropagationEvent],
    impact: ImpactMetrics,
    strategies: dict[RecoveryStrategyName, RecoveryResult] | None = None,
    winner_strategy: RecoveryStrategyName | None = None,
) -> ExplanationOutput:
    node_map = {n.id: n for n in nodes}
    G = build_nx_graph(nodes, edges)

    seed_names = [node_map[nid].name for nid in initial_failed_nodes if nid in node_map]
    seed_label = ", ".join(seed_names) if seed_names else "selected seed component(s)"

    # Rank critical components by downstream blast radius & criticality
    affected_ids = {
        ev.node_id for ev in event_log if ev.new_state in ("failed", "degraded")
    } | set(initial_failed_nodes)

    ranked_critical: list[tuple[float, str, int, float]] = []
    for nid in affected_ids:
        if nid not in node_map:
            continue
        node = node_map[nid]
        downstream_c = get_downstream_impact_count(G, nid)
        score = node.criticality * (1 + downstream_c)
        ranked_critical.append((score, node.name, downstream_c, node.criticality))
    ranked_critical.sort(reverse=True)

    critical_components = [
        f"{name} (criticality {crit:.2f}, {down} downstream dependents)"
        for _, name, down, crit in ranked_critical[:5]
    ]

    mandatory_hops = sum(1 for ev in event_log if "mandatory" in ev.dependency_types)
    threshold_hops = sum(1 for ev in event_log if "threshold" in ev.dependency_types)
    optional_hops = sum(1 for ev in event_log if "optional" in ev.dependency_types)

    summary = (
        f"In the simulated '{network_name}' topology, failing {seed_label} affected "
        f"{impact.affected_services} of {impact.total_services} services "
        f"({impact.failed_services} failed, {impact.degraded_services} degraded) across "
        f"{impact.propagation_depth} propagation wave(s), reducing operational availability "
        f"from 100.0% to {impact.effective_availability_pct:.1f}% "
        f"(criticality-weighted: {impact.weighted_availability_pct:.1f}%)."
    )

    propagation_reasoning = (
        f"Failure propagated deterministically along directed dependency edges: "
        f"{mandatory_hops} mandatory-dependency cascade(s), {threshold_hops} threshold-triggered "
        f"state change(s), and {optional_hops} optional-dependency degradation(s). "
        f"Total estimated simulated impact score is {impact.total_estimated_impact:.1f}, "
        f"with {impact.critical_services_affected} high-criticality service(s) (>= 0.75) impacted."
    )

    trade_offs: list[str] = []
    if strategies and winner_strategy:
        win = strategies[winner_strategy]
        rand_r = strategies.get("random")
        imp_r = strategies.get("highest_impact")
        opt_r = strategies.get("budget_optimized")

        recovery_recommendation = (
            f"{win.strategy_label} achieved the best result under the selected evaluation criterion, "
            f"restoring {win.services_restored}/{win.initial_affected_count} affected services "
            f"to reach {win.final_system_availability:.1f}% system availability at cost "
            f"{win.total_recovery_cost:.1f} in {win.recovery_duration:.1f}h."
        )

        if rand_r and opt_r:
            delta_av = round(opt_r.final_system_availability - rand_r.final_system_availability, 2)
            trade_offs.append(
                f"Budget-Aware Optimization changed final availability by {delta_av:+.2f} percentage points "
                f"compared to Random Recovery (cost {opt_r.total_recovery_cost:.1f} vs {rand_r.total_recovery_cost:.1f})."
            )
        if imp_r and opt_r:
            trade_offs.append(
                f"Highest Impact First restored {imp_r.services_restored} services (cost {imp_r.total_recovery_cost:.1f}, "
                f"duration {imp_r.recovery_duration:.1f}h) versus Budget-Aware Optimization restoring {opt_r.services_restored} "
                f"services (cost {opt_r.total_recovery_cost:.1f}, duration {opt_r.recovery_duration:.1f}h)."
            )
        trade_offs.append(
            "Mandatory upstream prerequisites constrain recovery order: downstream services cannot be restored "
            "until upstream providers return to a healthy state."
        )
    else:
        recovery_recommendation = (
            f"Full restoration of all affected services requires an estimated budget of "
            f"{impact.total_recovery_cost_needed:.1f}. Prioritize upstream mandatory roots first so "
            f"dependent services become eligible for parallel team recovery."
        )
        trade_offs.append(
            "Under constrained budgets, restoring high-fanout upstream foundations unlocks multiple "
            "downstream services but can leave expensive leaf services unrestored."
        )

    resilience_suggestions: list[str] = []
    if ranked_critical:
        top_name = ranked_critical[0][1]
        resilience_suggestions.append(
            f"Introduce redundancy or failover for '{top_name}', which has the largest combined criticality and blast radius."
        )
    if mandatory_hops > 0:
        resilience_suggestions.append(
            "Convert strict mandatory links to graceful-degradation (optional) or multi-provider threshold dependencies where feasible (e.g., circuit breakers, cached fallbacks)."
        )
    resilience_suggestions.append(
        "Pre-stage recovery runbooks and parallel team assignments for root database/identity nodes to shorten prerequisite wait chains."
    )

    return ExplanationOutput(
        source="deterministic_engine",
        summary=summary,
        propagation_reasoning=propagation_reasoning,
        critical_components=critical_components,
        recovery_recommendation=recovery_recommendation,
        trade_offs=trade_offs,
        resilience_suggestions=resilience_suggestions,
    )


def generate_explanation(
    network_name: str,
    nodes: list[ServiceNode],
    edges: list[DependencyEdge],
    initial_failed_nodes: list[str],
    event_log: list[PropagationEvent],
    impact: ImpactMetrics,
    strategies: dict[RecoveryStrategyName, RecoveryResult] | None = None,
    winner_strategy: RecoveryStrategyName | None = None,
) -> ExplanationOutput:
    """
    Generate explanation strictly from verified backend simulation outputs.
    Uses Gemini API when GEMINI_API_KEY is configured; otherwise returns the deterministic engine output.
    """
    fallback = _build_deterministic_explanation(
        network_name=network_name,
        nodes=nodes,
        edges=edges,
        initial_failed_nodes=initial_failed_nodes,
        event_log=event_log,
        impact=impact,
        strategies=strategies,
        winner_strategy=winner_strategy,
    )

    api_key = os.environ.get("GEMINI_API_KEY", "").strip()
    if not api_key:
        return fallback

    payload_facts: dict[str, Any] = {
        "network_name": network_name,
        "initial_failed_nodes": initial_failed_nodes,
        "impact": {
            "total_services": impact.total_services,
            "healthy_services": impact.healthy_services,
            "degraded_services": impact.degraded_services,
            "failed_services": impact.failed_services,
            "effective_availability_pct": impact.effective_availability_pct,
            "weighted_availability_pct": impact.weighted_availability_pct,
            "critical_services_affected": impact.critical_services_affected,
            "propagation_depth": impact.propagation_depth,
            "total_estimated_impact": impact.total_estimated_impact,
            "total_recovery_cost_needed": impact.total_recovery_cost_needed,
        },
        "events": [
            {
                "step": e.step,
                "node": e.node_name,
                "new_state": e.new_state,
                "reason": e.reason,
            }
            for e in event_log[:25]
        ],
    }
    if strategies:
        payload_facts["strategies"] = {
            k: {
                "services_restored": v.services_restored,
                "final_system_availability": v.final_system_availability,
                "total_recovery_cost": v.total_recovery_cost,
                "remaining_budget": v.remaining_budget,
                "recovery_duration": v.recovery_duration,
                "sequence": [a.node_name for a in v.sequence],
            }
            for k, v in strategies.items()
        }
        payload_facts["winner_strategy"] = winner_strategy

    prompt = (
        "You are a reliability engineering analyst interpreting simulated graph data. "
        "Explain ONLY the provided JSON metrics without inventing or altering any numbers. "
        "Return strict JSON with keys: summary (string), propagation_reasoning (string), "
        "critical_components (array of strings), recovery_recommendation (string), "
        "trade_offs (array of strings), resilience_suggestions (array of strings).\n\n"
        f"DATA:\n{json.dumps(payload_facts)}"
    )

    try:
        model = os.environ.get("GEMINI_MODEL", "gemini-2.5-flash")
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{model}:generateContent?key={api_key}"
        resp = httpx.post(
            url,
            json={
                "contents": [{"parts": [{"text": prompt}]}],
                "generationConfig": {"responseMimeType": "application/json", "temperature": 0.2},
            },
            timeout=12.0,
        )
        resp.raise_for_status()
        data = resp.json()
        text = data["candidates"][0]["content"]["parts"][0]["text"]
        parsed = json.loads(text)
        return ExplanationOutput(
            source="gemini",
            summary=str(parsed.get("summary", fallback.summary)),
            propagation_reasoning=str(parsed.get("propagation_reasoning", fallback.propagation_reasoning)),
            critical_components=[str(x) for x in parsed.get("critical_components", fallback.critical_components)],
            recovery_recommendation=str(parsed.get("recovery_recommendation", fallback.recovery_recommendation)),
            trade_offs=[str(x) for x in parsed.get("trade_offs", fallback.trade_offs)],
            resilience_suggestions=[str(x) for x in parsed.get("resilience_suggestions", fallback.resilience_suggestions)],
        )
    except Exception:
        return fallback
