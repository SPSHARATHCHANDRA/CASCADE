"""Resource-constrained recovery simulation and strategy optimization engine."""

import random
from time import perf_counter
import networkx as nx

from ..schemas import (
    DependencyEdge,
    HealthStatus,
    PriorityWeights,
    RecoveryAction,
    RecoveryResult,
    RecoveryStrategyName,
    RecoveryTimelinePoint,
    ServiceNode,
)
from .graph_engine import build_nx_graph
from .impact_engine import (
    compute_availability_metrics,
    compute_service_utility,
    service_recovery_cost,
    service_recovery_time,
)


def _prerequisites_satisfied(
    G: nx.DiGraph,
    node_map: dict[str, ServiceNode],
    node_id: str,
    states: dict[str, HealthStatus],
) -> tuple[bool, list[str], str]:
    """
    A service can begin recovery only if:
    1) All mandatory upstream dependencies are currently 'healthy'.
    2) Threshold upstream dependencies have failure ratio strictly below node.failure_threshold.
    """
    in_edges = list(G.in_edges(node_id, data=True))
    checked: list[str] = []
    unmet_mandatory: list[str] = []
    threshold_edges: list[tuple[str, dict]] = []

    for u, _v, data in in_edges:
        dep_type = data.get("dependency_type", "mandatory")
        if dep_type == "mandatory":
            checked.append(u)
            if states.get(u) != "healthy":
                unmet_mandatory.append(G.nodes[u]["name"])
        elif dep_type == "threshold":
            checked.append(u)
            threshold_edges.append((u, data))

    if unmet_mandatory:
        return False, checked, f"Blocked by mandatory dependencies: {', '.join(unmet_mandatory)}"

    if threshold_edges:
        node = node_map[node_id]
        total_w = sum(float(d.get("weight", 1.0)) for _, d in threshold_edges) or 1.0
        fail_w = 0.0
        for u, d in threshold_edges:
            w = float(d.get("weight", 1.0))
            st = states.get(u, "healthy")
            if st in ("failed", "recovering"):
                fail_w += w
            elif st == "degraded":
                fail_w += 0.5 * w
        if (fail_w / total_w) >= node.failure_threshold:
            return False, checked, "Blocked until threshold upstream dependencies recover"

    return True, checked, "All prerequisites satisfied"


def _highest_impact_score(
    G: nx.DiGraph,
    node: ServiceNode,
    states: dict[str, HealthStatus],
    weights: PriorityWeights,
) -> float:
    """Score based on criticality, affected downstream dependents, and optional cost efficiency."""
    affected_downstream = sum(
        1 for d in nx.descendants(G, node.id) if states.get(d) in ("failed", "degraded")
    )
    direct_dependents = sum(
        1 for d in G.successors(node.id) if states.get(d) in ("failed", "degraded")
    )
    total_nodes = max(len(G.nodes), 1)
    dep_norm = (affected_downstream + 0.5 * direct_dependents) / total_nodes
    cost = max(service_recovery_cost(node, states[node.id]), 1.0)
    eff_norm = min(1.0, 10.0 / cost)
    return round(
        (weights.criticality * node.criticality)
        + (weights.dependents * dep_norm * 2.0)
        + (weights.cost_efficiency * eff_norm * 0.25),
        4,
    )


def _plan_budget_optimized_sequence(
    G: nx.DiGraph,
    nodes: list[ServiceNode],
    initial_states: dict[str, HealthStatus],
    budget: float,
    time_limit: float,
    available_teams: int,
    weights: PriorityWeights,
) -> tuple[list[str], str]:
    """
    Bounded beam-search lookahead planner for dependency-aware recovery under budget & time.
    Uses exact search when <= 8 affected services, or bounded beam search (width=20) otherwise.
    Does not claim global mathematical optimality for large graphs with parallel team scheduling.
    """
    node_map = {n.id: n for n in nodes}
    affected_ids = [n.id for n in nodes if initial_states.get(n.id) in ("failed", "degraded")]
    if not affected_ids:
        return [], "No affected services required optimization."

    beam_width = 64 if len(affected_ids) <= 8 else 20
    is_exact_mode = len(affected_ids) <= 8

    # State in beam: (score, total_avail_gain, neg_cost, states_dict, remaining_budget, approx_time_load, order_list)
    def eval_state(st: dict[str, HealthStatus], rem_b: float, order: list[str]) -> tuple[float, float, float]:
        _, eff_avail, w_avail = compute_availability_metrics(nodes, st)
        restored_n = len(order)
        # Maximize weighted + effective availability + count restored, tie-break by remaining budget
        objective = (
            (weights.criticality * w_avail)
            + ((1.0 - weights.criticality) * eff_avail)
            + (restored_n * 1.5)
            + (weights.cost_efficiency * (rem_b / max(budget, 1.0)) * 5.0)
        )
        return objective, w_avail, rem_b

    init_obj, init_w, init_rem = eval_state(initial_states, budget, [])
    beam = [(init_obj, init_w, init_rem, dict(initial_states), budget, 0.0, [])]
    best_state = beam[0]

    max_depth = len(affected_ids)
    for _ in range(max_depth):
        candidates = []
        seen_sets: dict[frozenset[str], float] = {}
        for _, _, _, st, rem_b, time_load, order in beam:
            expanded = False
            for nid in affected_ids:
                if st.get(nid) not in ("failed", "degraded"):
                    continue
                ok, _, _ = _prerequisites_satisfied(G, node_map, nid, st)
                if not ok:
                    continue
                node = node_map[nid]
                cost = service_recovery_cost(node, st[nid])
                dur = service_recovery_time(node, st[nid])
                if cost > rem_b + 1e-9:
                    continue
                # Conservative parallel time bound check
                if dur > time_limit + 1e-9 or (time_load + dur / max(available_teams, 1)) > time_limit * 1.25:
                    continue

                next_st = dict(st)
                next_st[nid] = "healthy"
                next_rem = round(rem_b - cost, 4)
                next_order = order + [nid]
                next_load = time_load + (dur / max(available_teams, 1))
                obj, w_av, _ = eval_state(next_st, next_rem, next_order)

                # Unlock bonus for downstream services made eligible by restoring nid
                unlock_bonus = sum(
                    node_map[succ].criticality * 2.0
                    for succ in G.successors(nid)
                    if next_st.get(succ) in ("failed", "degraded")
                )
                rank_score = obj + unlock_bonus * 0.25

                key = frozenset(next_order)
                if key not in seen_sets or rank_score > seen_sets[key]:
                    seen_sets[key] = rank_score
                    entry = (rank_score, w_av, next_rem, next_st, next_rem, next_load, next_order)
                    candidates.append(entry)
                    expanded = True
                    if (obj, w_av, next_rem) > (best_state[0], best_state[1], best_state[2]):
                        best_state = entry

            if not expanded:
                if (best_state[0], best_state[1], best_state[2]) < eval_state(st, rem_b, order):
                    best_state = (init_obj, init_w, rem_b, st, rem_b, time_load, order)

        if not candidates:
            break
        candidates.sort(key=lambda x: (x[0], x[1], x[2]), reverse=True)
        beam = candidates[:beam_width]

    note = (
        "Bounded dependency-aware lookahead planner (exact prefix search over small failure set, "
        "heuristic parallel team scheduling)."
        if is_exact_mode
        else f"Bounded beam-search lookahead planner (beam width={beam_width}) optimizing availability under budget, prerequisite, and time constraints; near-optimal heuristic, not guaranteed globally optimal."
    )
    return best_state[6], note


def _plan_backward_recovery_sequence(
    G: nx.DiGraph,
    nodes: list[ServiceNode],
    initial_states: dict[str, HealthStatus],
    budget: float,
    stage_budgets: list[float],
) -> tuple[list[str], str]:
    """Build a total-budget candidate, then prune its prefixes against staged limits."""
    node_map = {node.id: node for node in nodes}
    affected_ids = [
        node.id for node in nodes if initial_states.get(node.id) in ("failed", "degraded")
    ]
    planning_states = dict(initial_states)
    remaining = budget
    order: list[str] = []

    while True:
        candidates: list[tuple[float, str, float]] = []
        current_utility = compute_service_utility(nodes, planning_states)
        for node_id in affected_ids:
            if planning_states.get(node_id) not in ("failed", "degraded"):
                continue
            ready, _, _ = _prerequisites_satisfied(G, node_map, node_id, planning_states)
            if not ready:
                continue
            cost = service_recovery_cost(node_map[node_id], planning_states[node_id])
            if cost > remaining:
                continue
            next_states = dict(planning_states)
            next_states[node_id] = "healthy"
            marginal = max(0.0, compute_service_utility(nodes, next_states) - current_utility)
            ratio = float("inf") if cost == 0 and marginal > 0 else marginal / max(cost, 1e-9)
            candidates.append((ratio, node_id, cost))

        if not candidates:
            break
        candidates.sort(key=lambda item: (item[0], -item[2], item[1]), reverse=True)
        _, selected, cost = candidates[0]
        planning_states[selected] = "healthy"
        remaining = max(0.0, remaining - cost)
        order.append(selected)

    def replay_and_score(candidate_order: list[str]) -> tuple[list[str], dict[str, float]]:
        states = dict(initial_states)
        scores: dict[str, float] = {}
        feasible_order: list[str] = []
        for node_id in candidate_order:
            if states.get(node_id) not in ("failed", "degraded"):
                continue
            ready, _, _ = _prerequisites_satisfied(G, node_map, node_id, states)
            if not ready:
                continue
            before = compute_service_utility(nodes, states)
            cost = service_recovery_cost(node_map[node_id], states[node_id])
            states[node_id] = "healthy"
            marginal = max(0.0, compute_service_utility(nodes, states) - before)
            scores[node_id] = float("inf") if cost == 0 and marginal > 0 else marginal / max(cost, 1e-9)
            feasible_order.append(node_id)
        return feasible_order, scores

    order, scores = replay_and_score(order)
    while order:
        violating_index: int | None = None
        for index in reversed(range(len(order))):
            cumulative_cost = sum(
                service_recovery_cost(node_map[node_id], initial_states[node_id])
                for node_id in order[: index + 1]
            )
            cap = stage_budgets[min(index, len(stage_budgets) - 1)]
            if cumulative_cost > cap:
                violating_index = index
                break
        if violating_index is None:
            break

        lowest_value_id = min(
            order[: violating_index + 1],
            key=lambda node_id: (scores[node_id], node_id),
        )
        order = [node_id for node_id in order if node_id != lowest_value_id]
        order, scores = replay_and_score(order)

    return order, (
        "Research-inspired backward recovery: constructs a candidate plan under the total budget, "
        "then prunes low marginal-utility-per-cost actions from violating stage prefixes. "
        "Marginal values and dependency feasibility are recalculated after pruning; this heuristic "
        "does not claim global optimality or equivalence to the paper's Max-R formulation."
    )


def run_recovery_strategy(
    nodes: list[ServiceNode],
    edges: list[DependencyEdge],
    initial_failed_states: dict[str, HealthStatus],
    strategy: RecoveryStrategyName,
    budget: float,
    time_limit: float,
    available_teams: int,
    priority_weights: PriorityWeights | None = None,
    seed: int = 42,
    stage_budgets: list[float] | None = None,
) -> RecoveryResult:
    """Simulate resource-constrained recovery on a clean copy of the failed network."""
    started_at = perf_counter()
    weights = priority_weights or PriorityWeights()
    node_map = {n.id: n for n in nodes}
    G = build_nx_graph(nodes, edges)

    # Identical initial copy for every strategy
    states: dict[str, HealthStatus] = dict(initial_failed_states)
    _, init_eff_avail, _ = compute_availability_metrics(nodes, states)
    initial_affected_ids = [nid for nid, st in states.items() if st in ("failed", "degraded")]

    rng = random.Random(seed)
    planned_order: list[str] = []
    algo_note = ""
    effective_stage_budgets = stage_budgets
    if strategy == "backward_recovery" and effective_stage_budgets is None:
        stage_count = max(len(initial_affected_ids), 1)
        effective_stage_budgets = [
            round(budget * index / stage_count, 4)
            for index in range(1, stage_count + 1)
        ]
        effective_stage_budgets[-1] = budget

    if strategy == "random":
        strategy_label = "Strategy A: Random Recovery"
        algo_note = f"Selects eligible prerequisite-ready services uniformly at random (seed={seed})."
    elif strategy == "highest_impact":
        strategy_label = "Strategy B: Highest Impact First"
        algo_note = "Greedily prioritizes eligible services with highest criticality and downstream blast radius."
    elif strategy == "backward_recovery":
        strategy_label = "Research-Inspired Backward Recovery"
        planned_order, algo_note = _plan_backward_recovery_sequence(
            G,
            nodes,
            states,
            budget,
            effective_stage_budgets or [budget],
        )
    else:
        strategy_label = "Strategy C: Budget-Aware Optimized Recovery"
        planned_order, algo_note = _plan_budget_optimized_sequence(
            G, nodes, states, budget, time_limit, available_teams, weights
        )

    planned_rank = {nid: idx for idx, nid in enumerate(planned_order)}

    remaining_budget = float(budget)
    current_time = 0.0
    team_free_at = [0.0 for _ in range(available_teams)]
    in_flight: list[tuple[float, int, str, RecoveryAction]] = []
    actions: list[RecoveryAction] = []
    restored_ids: list[str] = []
    initial_utility = compute_service_utility(nodes, states)
    cumulative_restored_utility = 0.0
    timeline: list[RecoveryTimelinePoint] = [
        RecoveryTimelinePoint(
            time=0.0,
            restored_count=0,
            availability_pct=init_eff_avail,
            weighted_availability_pct=compute_availability_metrics(nodes, states)[2],
            restored_utility=0.0,
            cumulative_restored_utility=0.0,
            cumulative_cost=0.0,
        )
    ]
    cumulative_cost = 0.0
    action_counter = 0
    stage_cursor = 0

    while True:
        # 1. Finish any recoveries completing at or before current_time
        still_flying = []
        completed_now = False
        for end_t, team_idx, nid, act in sorted(in_flight, key=lambda x: x[0]):
            if end_t <= current_time + 1e-9:
                states[nid] = "healthy"
                restored_ids.append(nid)
                completed_now = True
                utility_now = compute_service_utility(nodes, states)
                cumulative_restored_utility += max(0.0, utility_now - initial_utility)
            else:
                still_flying.append((end_t, team_idx, nid, act))
        in_flight = still_flying

        if completed_now:
            _, eff_av, weighted_av = compute_availability_metrics(nodes, states)
            timeline.append(
                RecoveryTimelinePoint(
                    time=round(current_time, 2),
                    stage=max(
                        (act.stage for act in actions if act.end_time <= current_time + 1e-9),
                        default=0,
                    ),
                    restored_count=len(restored_ids),
                    availability_pct=eff_av,
                    weighted_availability_pct=weighted_av,
                    restored_utility=round(
                        max(0.0, compute_service_utility(nodes, states) - initial_utility), 6
                    ),
                    cumulative_restored_utility=round(cumulative_restored_utility, 6),
                    cumulative_cost=round(cumulative_cost, 2),
                )
            )

        # 2. Assign eligible services to free teams
        while True:
            free_teams = [idx for idx, free_t in enumerate(team_free_at) if free_t <= current_time + 1e-9]
            if not free_teams:
                break

            feasible: list[tuple[float, str, list[str], float, float]] = []
            stage_cap = (
                effective_stage_budgets[min(stage_cursor, len(effective_stage_budgets) - 1)]
                if effective_stage_budgets
                else budget
            )
            for nid in initial_affected_ids:
                if states.get(nid) not in ("failed", "degraded"):
                    continue
                ok, prereqs, _ = _prerequisites_satisfied(G, node_map, nid, states)
                if not ok:
                    continue
                node = node_map[nid]
                cost = service_recovery_cost(node, states[nid])
                dur = service_recovery_time(node, states[nid])
                if (
                    cost <= remaining_budget
                    and cumulative_cost + cost <= stage_cap
                    and (current_time + dur) <= time_limit + 1e-9
                ):
                    if strategy == "highest_impact":
                        score = _highest_impact_score(G, node, states, weights)
                    elif strategy == "budget_optimized":
                        if nid in planned_rank:
                            score = 10000.0 - planned_rank[nid]
                        else:
                            # Fallback efficiency score if beam plan didn't include a residual feasible node
                            score = _highest_impact_score(G, node, states, weights) / max(cost, 1.0)
                    else:
                        score = 1.0
                    feasible.append((score, nid, prereqs, cost, dur))

            if not feasible:
                if effective_stage_budgets and stage_cursor < len(effective_stage_budgets) - 1:
                    stage_cursor += 1
                    continue
                break

            if strategy == "random":
                chosen = rng.choice(feasible)
            else:
                feasible.sort(key=lambda x: (x[0], -x[3], -x[4]), reverse=True)
                chosen = feasible[0]

            score, nid, prereqs, cost, dur = chosen
            team_idx = free_teams[0]
            action_stage = stage_cursor + 1
            if effective_stage_budgets:
                stage_cursor = min(stage_cursor + 1, len(effective_stage_budgets) - 1)
            prev_state = states[nid]
            states[nid] = "recovering"
            remaining_budget = max(0.0, remaining_budget - cost)
            cumulative_cost += cost
            start_t = round(current_time, 2)
            end_t = round(current_time + dur, 2)
            team_free_at[team_idx] = end_t
            action_counter += 1

            rationale = (
                "Randomly selected among prerequisite-ready services."
                if strategy == "random"
                else f"Impact score {score:.2f} with {len(list(G.successors(nid)))} direct dependents."
                if strategy == "highest_impact"
                else f"Selected by budget-aware planner (cost {cost}, unlocks downstream recovery within budget/time)."
                if strategy == "budget_optimized"
                else f"Selected by backward plan at stage {action_stage}; marginal utility and budget feasibility were evaluated across stages."
            )

            action = RecoveryAction(
                order=action_counter,
                stage=action_stage,
                node_id=nid,
                node_name=node_map[nid].name,
                previous_state=prev_state,
                restored_state="healthy",
                cost=cost,
                duration=dur,
                start_time=start_t,
                end_time=end_t,
                team_id=team_idx + 1,
                prerequisites_checked=prereqs,
                score=round(score, 3),
                rationale=rationale,
            )
            actions.append(action)
            in_flight.append((end_t, team_idx, nid, action))

        if not in_flight:
            break

        next_time = min(item[0] for item in in_flight)
        current_time = next_time

    # Any node somehow still marked recovering shouldn't exist, ensure invariant
    unrestored_ids = [nid for nid in initial_affected_ids if nid not in restored_ids]
    skipped_reasons: dict[str, str] = {}
    for nid in unrestored_ids:
        node = node_map[nid]
        ok, _, msg = _prerequisites_satisfied(G, node_map, nid, states)
        cost = service_recovery_cost(node, states[nid])
        dur = service_recovery_time(node, states[nid])
        if not ok:
            skipped_reasons[nid] = msg
        elif cost > remaining_budget + 1e-9:
            skipped_reasons[nid] = f"Insufficient remaining budget (needs {cost}, remaining {remaining_budget})"
        elif dur > time_limit + 1e-9:
            skipped_reasons[nid] = f"Recovery duration ({dur}h) exceeds time limit ({time_limit}h)"
        else:
            skipped_reasons[nid] = "Could not be scheduled within remaining time window and team capacity"

    _, final_eff_avail, final_w_avail = compute_availability_metrics(nodes, states)
    total_cost = round(sum(a.cost for a in actions), 2)
    total_duration = round(max((a.end_time for a in actions), default=0.0), 2)
    gain_pct = round(final_eff_avail - init_eff_avail, 2)
    efficiency = round(gain_pct / max(total_cost, 1.0), 4) if total_cost > 0 else 0.0

    # Verify invariants explicitly
    no_negative_budget = remaining_budget >= -1e-9
    no_duplicate_actions = len({a.node_id for a in actions}) == len(actions)
    prereq_ok = True
    sim_check_states = dict(initial_failed_states)
    for act in sorted(actions, key=lambda x: (x.start_time, x.order)):
        # Any prerequisite that was completed before act.start_time is healthy
        for prev_act in actions:
            if prev_act.end_time <= act.start_time + 1e-9 and prev_act.node_id != act.node_id:
                sim_check_states[prev_act.node_id] = "healthy"
        ok, _, _ = _prerequisites_satisfied(G, node_map, act.node_id, sim_check_states)
        if not ok:
            prereq_ok = False
            break

    stage_budget_ok = True
    if effective_stage_budgets:
        spent = 0.0
        last_stage = max((action.stage for action in actions), default=0)
        for stage in range(1, last_stage + 1):
            spent += sum(action.cost for action in actions if action.stage == stage)
            cap = effective_stage_budgets[min(stage - 1, len(effective_stage_budgets) - 1)]
            if spent > cap + 1e-9:
                stage_budget_ok = False
                break

    final_utility = compute_service_utility(nodes, states)
    return RecoveryResult(
        strategy=strategy,
        strategy_label=strategy_label,
        algorithm_note=algo_note,
        initial_affected_count=len(initial_affected_ids),
        services_restored=len(restored_ids),
        restored_node_ids=restored_ids,
        unrestored_node_ids=unrestored_ids,
        total_recovery_cost=total_cost,
        remaining_budget=max(0.0, round(remaining_budget, 2)),
        recovery_duration=total_duration,
        final_system_availability=final_eff_avail,
        final_weighted_availability=final_w_avail,
        availability_gain_pct=gain_pct,
        recovery_efficiency=efficiency,
        budget_utilization_pct=round((total_cost / budget) * 100.0, 2) if budget > 0 else 0.0,
        final_restored_utility=round(max(0.0, final_utility - initial_utility), 6),
        cumulative_restored_utility=round(cumulative_restored_utility, 6),
        execution_time_seconds=round(perf_counter() - started_at, 6),
        sequence=actions,
        timeline=timeline,
        final_states=states,
        skipped_reasons=skipped_reasons,
        invariants_verified={
            "no_negative_budget": no_negative_budget,
            "no_duplicate_actions": no_duplicate_actions,
            "prerequisites_respected": prereq_ok,
            "stage_budgets_respected": stage_budget_ok,
        },
    )
