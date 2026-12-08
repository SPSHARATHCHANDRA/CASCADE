"""Backend impact analysis calculations for CASCADE simulations."""

from ..schemas import (
    BeforeAfterComparison,
    DependencyEdge,
    HealthDistribution,
    HealthStatus,
    ImpactMetrics,
    PropagationEvent,
    ServiceNode,
    SimulationStepSnapshot,
)
from .graph_engine import build_nx_graph, detect_cycles, get_downstream_impact_count


CRITICALITY_THRESHOLD = 0.75


def service_recovery_cost(node: ServiceNode, state: HealthStatus) -> float:
    """Cost to restore a failed (100%) or degraded (50%) service."""
    if state == "failed":
        return float(node.recovery_cost)
    if state == "degraded":
        return round(float(node.recovery_cost) * 0.5, 2)
    return 0.0


def service_recovery_time(node: ServiceNode, state: HealthStatus) -> float:
    """Duration to restore a failed (100%) or degraded (50%) service."""
    if state == "failed":
        return float(node.recovery_time)
    if state == "degraded":
        return round(float(node.recovery_time) * 0.5, 2)
    return 0.0


def compute_availability_metrics(
    nodes: list[ServiceNode],
    states: dict[str, HealthStatus],
) -> tuple[float, float, float]:
    """Return (strict_available_pct, effective_availability_pct, weighted_availability_pct)."""
    total = len(nodes)
    if total == 0:
        return 100.0, 100.0, 100.0

    healthy_c = sum(1 for n in nodes if states.get(n.id, "healthy") == "healthy")
    degraded_c = sum(1 for n in nodes if states.get(n.id, "healthy") == "degraded")

    strict_pct = round((healthy_c / total) * 100.0, 2)
    effective_pct = round(((healthy_c + 0.5 * degraded_c) / total) * 100.0, 2)

    total_crit = sum(max(n.criticality, 0.05) for n in nodes)
    healthy_crit = sum(
        max(n.criticality, 0.05)
        * (1.0 if states.get(n.id, "healthy") == "healthy" else 0.5 if states.get(n.id, "healthy") == "degraded" else 0.0)
        for n in nodes
    )
    weighted_pct = round((healthy_crit / total_crit) * 100.0, 2) if total_crit > 0 else 100.0
    return strict_pct, effective_pct, weighted_pct


def compute_service_utility(
    nodes: list[ServiceNode],
    states: dict[str, HealthStatus],
) -> float:
    """Return normalized criticality-weighted operational utility in [0, 1]."""
    total_weight = sum(max(node.criticality, 0.05) for node in nodes)
    if total_weight == 0:
        return 1.0

    utility = 0.0
    for node in nodes:
        status = states.get(node.id, "healthy")
        availability = 1.0 if status == "healthy" else 0.5 if status == "degraded" else 0.0
        utility += max(node.criticality, 0.05) * availability
    return utility / total_weight


def calculate_impact_metrics(
    nodes: list[ServiceNode],
    edges: list[DependencyEdge],
    steps: list[SimulationStepSnapshot],
    event_log: list[PropagationEvent],
    final_states: dict[str, HealthStatus],
) -> ImpactMetrics:
    """Calculate all impact metrics strictly from simulated graph state."""
    G = build_nx_graph(nodes, edges)
    has_cycles, cycle_nodes = detect_cycles(G)

    total = len(nodes)
    healthy_c = sum(1 for s in final_states.values() if s == "healthy")
    degraded_c = sum(1 for s in final_states.values() if s == "degraded")
    failed_c = sum(1 for s in final_states.values() if s == "failed")
    recovering_c = sum(1 for s in final_states.values() if s == "recovering")
    affected_c = degraded_c + failed_c

    strict_pct, effective_pct, weighted_pct = compute_availability_metrics(nodes, final_states)

    critical_ids = [
        n.id
        for n in nodes
        if n.criticality >= CRITICALITY_THRESHOLD and final_states.get(n.id) in ("degraded", "failed")
    ]

    total_impact = 0.0
    total_cost_needed = 0.0
    for node in nodes:
        st = final_states.get(node.id, "healthy")
        if st in ("failed", "degraded"):
            severity_factor = 1.0 if st == "failed" else 0.5
            downstream_c = get_downstream_impact_count(G, node.id)
            total_impact += node.criticality * severity_factor * (1.0 + 0.25 * downstream_c) * 100.0
            total_cost_needed += service_recovery_cost(node, st)

    propagation_depth = max((s.step for s in steps), default=0)

    before_after = BeforeAfterComparison(
        before_healthy=total,
        after_healthy=healthy_c,
        before_availability_pct=100.0,
        after_availability_pct=effective_pct,
        availability_drop_pct=round(100.0 - effective_pct, 2),
        before_weighted_availability_pct=100.0,
        after_weighted_availability_pct=weighted_pct,
    )

    methodology_notes = {
        "available_services_pct": "Strict percentage of services in 'healthy' state: (healthy / total) * 100.",
        "effective_availability_pct": "Operational availability counting 'healthy' as 1.0 and 'degraded' as 0.5.",
        "weighted_availability_pct": "Criticality-weighted operational availability across all services.",
        "total_estimated_impact": "Sum over affected services of criticality * severity (1.0 failed, 0.5 degraded) * (1 + 0.25 * reachable_downstream_count) * 100.",
        "propagation_depth": "Maximum discrete propagation wave index reached before graph convergence.",
    }

    return ImpactMetrics(
        total_services=total,
        healthy_services=healthy_c,
        degraded_services=degraded_c,
        affected_services=affected_c,
        failed_services=failed_c,
        available_services_pct=strict_pct,
        effective_availability_pct=effective_pct,
        weighted_availability_pct=weighted_pct,
        critical_services_affected=len(critical_ids),
        critical_service_ids=critical_ids,
        total_estimated_impact=round(total_impact, 2),
        propagation_depth=propagation_depth,
        propagation_sequence=event_log,
        health_distribution=HealthDistribution(
            healthy=healthy_c,
            degraded=degraded_c,
            failed=failed_c,
            recovering=recovering_c,
        ),
        before_after=before_after,
        total_recovery_cost_needed=round(total_cost_needed, 2),
        has_cycles=has_cycles,
        cycle_nodes=cycle_nodes,
        methodology_notes=methodology_notes,
    )
