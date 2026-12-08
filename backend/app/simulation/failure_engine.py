"""Deterministic NetworkX-based cascading failure propagation engine."""

from ..schemas import (
    DependencyEdge,
    HealthStatus,
    PropagationEvent,
    ServiceNode,
    SimulationConfig,
    SimulationStepSnapshot,
)
from .graph_engine import GraphValidationError, build_nx_graph


SEVERITY: dict[HealthStatus, int] = {
    "healthy": 0,
    "recovering": 0,
    "degraded": 1,
    "failed": 2,
}


def _compute_edge_states(
    edges: list[DependencyEdge],
    states: dict[str, HealthStatus],
) -> dict[str, str]:
    edge_states: dict[str, str] = {}
    for edge in edges:
        src_state = states.get(edge.source, "healthy")
        tgt_state = states.get(edge.target, "healthy")
        if src_state == "failed" and tgt_state == "failed":
            edge_states[edge.id] = "propagated_failure"
        elif src_state in ("failed", "degraded") and tgt_state in ("degraded", "failed"):
            edge_states[edge.id] = "propagated_degradation"
        elif src_state in ("failed", "degraded"):
            edge_states[edge.id] = "strained"
        else:
            edge_states[edge.id] = "healthy"
    return edge_states


def _evaluate_node_state(
    G,
    node: ServiceNode,
    states: dict[str, HealthStatus],
    config: SimulationConfig,
) -> tuple[HealthStatus, list[str], list[str], str, list[str]]:
    """Evaluate next state for a single node from its incoming dependency edges."""
    in_edges = list(G.in_edges(node.id, data=True))
    if not in_edges:
        return states[node.id], [], [], "", []

    mandatory_failed: list[tuple[str, str]] = []
    mandatory_degraded: list[tuple[str, str]] = []
    threshold_edges: list[tuple[str, dict]] = []
    optional_affected: list[tuple[str, str, str, float]] = []

    for u, _v, data in in_edges:
        u_state = states[u]
        dep_type = data.get("dependency_type", "mandatory")
        edge_id = data.get("id", f"{u}->{node.id}")
        if dep_type == "mandatory":
            if u_state == "failed":
                mandatory_failed.append((u, edge_id))
            elif u_state == "degraded":
                mandatory_degraded.append((u, edge_id))
        elif dep_type == "threshold":
            threshold_edges.append((u, data))
        else:
            if u_state in ("failed", "degraded"):
                optional_affected.append((u, edge_id, u_state, float(data.get("weight", 1.0))))

    fail_thresh = (
        config.fail_threshold_override
        if config.fail_threshold_override is not None
        else node.failure_threshold
    )
    degrade_thresh = (
        config.degrade_threshold_override
        if config.degrade_threshold_override is not None
        else node.degrade_threshold
    )

    candidate: HealthStatus = states[node.id]
    triggers: list[str] = []
    dep_types: list[str] = []
    edge_ids: list[str] = []
    reasons: list[str] = []

    if mandatory_failed:
        candidate = "failed"
        triggers.extend([u for u, _ in mandatory_failed])
        edge_ids.extend([eid for _, eid in mandatory_failed])
        dep_types.append("mandatory")
        names = ", ".join(G.nodes[u]["name"] for u, _ in mandatory_failed)
        reasons.append(f"Mandatory dependency failure from {names}")

    if SEVERITY[candidate] < SEVERITY["failed"] and threshold_edges:
        total_weight = sum(float(d.get("weight", 1.0)) for _, d in threshold_edges)
        impact_weight = 0.0
        affected_thresh: list[tuple[str, str, float]] = []
        edge_specific_fail = False
        for u, d in threshold_edges:
            w = float(d.get("weight", 1.0))
            u_state = states[u]
            eid = d.get("id", f"{u}->{node.id}")
            if u_state == "failed":
                impact_weight += w
                affected_thresh.append((u, eid, 1.0))
                if d.get("threshold") is not None and 1.0 >= float(d["threshold"]):
                    edge_specific_fail = True
            elif u_state == "degraded":
                impact_weight += 0.5 * w
                affected_thresh.append((u, eid, 0.5))

        ratio = (impact_weight / total_weight) if total_weight > 0 else 0.0
        if ratio >= fail_thresh or edge_specific_fail:
            candidate = "failed"
            triggers.extend([u for u, _, _ in affected_thresh])
            edge_ids.extend([eid for _, eid, _ in affected_thresh])
            dep_types.append("threshold")
            reasons.append(
                f"Threshold dependency load ({ratio:.0%}) reached failure threshold ({fail_thresh:.0%})"
            )
        elif ratio >= degrade_thresh and SEVERITY[candidate] < SEVERITY["degraded"]:
            candidate = "degraded"
            triggers.extend([u for u, _, _ in affected_thresh])
            edge_ids.extend([eid for _, eid, _ in affected_thresh])
            dep_types.append("threshold")
            reasons.append(
                f"Threshold dependency load ({ratio:.0%}) reached degradation threshold ({degrade_thresh:.0%})"
            )

    if SEVERITY[candidate] < SEVERITY["degraded"] and mandatory_degraded:
        candidate = "degraded"
        triggers.extend([u for u, _ in mandatory_degraded])
        edge_ids.extend([eid for _, eid in mandatory_degraded])
        dep_types.append("mandatory")
        names = ", ".join(G.nodes[u]["name"] for u, _ in mandatory_degraded)
        reasons.append(f"Mandatory dependency degraded: {names}")

    if optional_affected:
        all_optional = [d for _, _, d in in_edges if d.get("dependency_type") == "optional"]
        total_opt_w = sum(float(d.get("weight", 1.0)) for d in all_optional) or 1.0
        opt_impact_w = sum(
            w * (1.0 if st == "failed" else 0.5) for _, _, st, w in optional_affected
        )
        opt_ratio = opt_impact_w / total_opt_w

        if not config.optional_degrades_only and opt_ratio >= fail_thresh and SEVERITY[candidate] < SEVERITY["failed"]:
            candidate = "failed"
            triggers.extend([u for u, _, _, _ in optional_affected])
            edge_ids.extend([eid for _, eid, _, _ in optional_affected])
            dep_types.append("optional")
            reasons.append(f"Optional dependency outage ratio ({opt_ratio:.0%}) exceeded failure threshold")
        elif SEVERITY[candidate] < SEVERITY["degraded"]:
            candidate = "degraded"
            triggers.extend([u for u, _, _, _ in optional_affected])
            edge_ids.extend([eid for _, eid, _, _ in optional_affected])
            dep_types.append("optional")
            names = ", ".join(G.nodes[u]["name"] for u, _, _, _ in optional_affected)
            reasons.append(f"Optional dependency disruption from {names}")

    # Preserve monotonic severity during failure propagation
    if SEVERITY[candidate] <= SEVERITY[states[node.id]]:
        return states[node.id], [], [], "", []

    dedup_triggers = list(dict.fromkeys(triggers))
    dedup_edges = list(dict.fromkeys(edge_ids))
    dedup_types = list(dict.fromkeys(dep_types))
    return candidate, dedup_triggers, dedup_types, "; ".join(reasons), dedup_edges


def run_failure_propagation(
    nodes: list[ServiceNode],
    edges: list[DependencyEdge],
    initial_failed_nodes: list[str],
    initial_degraded_nodes: list[str] | None = None,
    config: SimulationConfig | None = None,
) -> tuple[list[SimulationStepSnapshot], list[PropagationEvent], dict[str, HealthStatus]]:
    """Run deterministic wave-based cascading failure propagation using NetworkX."""
    cfg = config or SimulationConfig()
    initial_degraded = initial_degraded_nodes or []
    node_map = {n.id: n for n in nodes}

    for nid in initial_failed_nodes:
        if nid not in node_map:
            raise GraphValidationError(f"Initial failed service '{nid}' does not exist in network.")
    for nid in initial_degraded:
        if nid not in node_map:
            raise GraphValidationError(f"Initial degraded service '{nid}' does not exist in network.")

    G = build_nx_graph(nodes, edges)
    states: dict[str, HealthStatus] = {n.id: "healthy" for n in nodes}
    event_log: list[PropagationEvent] = []
    steps: list[SimulationStepSnapshot] = []

    step0_events: list[PropagationEvent] = []
    for nid in dict.fromkeys(initial_failed_nodes):
        prev = states[nid]
        states[nid] = "failed"
        ev = PropagationEvent(
            step=0,
            node_id=nid,
            node_name=node_map[nid].name,
            previous_state=prev,
            new_state="failed",
            triggered_by=[],
            dependency_types=["seed"],
            reason="Initial injected failure",
            affected_edge_ids=[],
        )
        step0_events.append(ev)
        event_log.append(ev)

    for nid in dict.fromkeys(initial_degraded):
        if states[nid] == "failed":
            continue
        prev = states[nid]
        states[nid] = "degraded"
        ev = PropagationEvent(
            step=0,
            node_id=nid,
            node_name=node_map[nid].name,
            previous_state=prev,
            new_state="degraded",
            triggered_by=[],
            dependency_types=["seed"],
            reason="Initial injected degradation",
            affected_edge_ids=[],
        )
        step0_events.append(ev)
        event_log.append(ev)

    def build_snapshot(step_num: int, step_events: list[PropagationEvent]) -> SimulationStepSnapshot:
        total = max(len(nodes), 1)
        healthy_c = sum(1 for s in states.values() if s == "healthy")
        degraded_c = sum(1 for s in states.values() if s == "degraded")
        failed_c = sum(1 for s in states.values() if s == "failed")
        avail_pct = round(((healthy_c + 0.5 * degraded_c) / total) * 100.0, 2)
        return SimulationStepSnapshot(
            step=step_num,
            node_states=dict(states),
            edge_states=_compute_edge_states(edges, states),
            events=step_events,
            healthy_count=healthy_c,
            degraded_count=degraded_c,
            failed_count=failed_c,
            availability_pct=avail_pct,
        )

    steps.append(build_snapshot(0, step0_events))

    seed_failed_set = set(initial_failed_nodes)
    for step_num in range(1, cfg.max_steps + 1):
        next_states = dict(states)
        step_events: list[PropagationEvent] = []

        for node in nodes:
            if node.id in seed_failed_set:
                continue
            new_state, triggers, dep_types, reason, edge_ids = _evaluate_node_state(
                G, node, states, cfg
            )
            if new_state != states[node.id]:
                next_states[node.id] = new_state
                ev = PropagationEvent(
                    step=step_num,
                    node_id=node.id,
                    node_name=node.name,
                    previous_state=states[node.id],
                    new_state=new_state,
                    triggered_by=triggers,
                    dependency_types=dep_types,
                    reason=reason,
                    affected_edge_ids=edge_ids,
                )
                step_events.append(ev)

        if not step_events:
            break

        states = next_states
        event_log.extend(step_events)
        steps.append(build_snapshot(step_num, step_events))

    return steps, event_log, states
