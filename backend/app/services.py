"""Persistence and orchestration services for CASCADE."""

import csv
import io
import json
import uuid
from typing import Any
from fastapi import HTTPException
from sqlalchemy.orm import Session

from .models import ExperimentRecord, NetworkRecord, SimulationRecord
from .scenarios import get_predefined_scenarios
from .schemas import (
    CompareStrategiesRequest,
    BackwardRecoveryComparisonRequest,
    BackwardRecoveryComparisonResponse,
    ComparisonCriterion,
    DependencyEdge,
    EdgeCreate,
    ExperimentSummary,
    ExplanationOutput,
    ImpactMetrics,
    NetworkCreate,
    NetworkGraph,
    NetworkUpdate,
    NodeCreate,
    Position,
    PriorityWeights,
    PropagationEvent,
    RecoveryRequest,
    RecoveryResult,
    RecoveryStrategyName,
    ResearchSweepRequest,
    ResearchSweepResponse,
    ServiceNode,
    SimulationConfig,
    SimulationRequest,
    SimulationResponse,
    SimulationStepSnapshot,
    StrategyComparisonResponse,
)
from .simulation.explainer import generate_explanation
from .simulation.failure_engine import run_failure_propagation
from .simulation.graph_engine import GraphValidationError, build_nx_graph, sync_node_adjacency
from .simulation.impact_engine import calculate_impact_metrics
from .simulation.recovery_engine import run_recovery_strategy


def _record_to_network(rec: NetworkRecord) -> NetworkGraph:
    nodes = [ServiceNode(**n) for n in json.loads(rec.nodes_json)]
    edges = [DependencyEdge(**e) for e in json.loads(rec.edges_json)]
    nodes, edges = sync_node_adjacency(nodes, edges)
    return NetworkGraph(
        id=rec.id,
        name=rec.name,
        description=rec.description,
        scenario_key=rec.scenario_key,
        is_scenario=rec.is_scenario,
        nodes=nodes,
        edges=edges,
        created_at=rec.created_at,
        updated_at=rec.updated_at,
    )


def seed_scenarios(db: Session) -> None:
    """Seed predefined simulated scenarios if not yet present."""
    for sc in get_predefined_scenarios():
        existing = db.query(NetworkRecord).filter(NetworkRecord.id == sc["id"]).first()
        nodes, edges = sync_node_adjacency(sc["nodes"], sc["edges"])
        if not existing:
            rec = NetworkRecord(
                id=sc["id"],
                name=sc["name"],
                description=sc["description"],
                scenario_key=sc["scenario_key"],
                is_scenario=True,
                nodes_json=json.dumps([n.model_dump() for n in nodes]),
                edges_json=json.dumps([e.model_dump() for e in edges]),
            )
            db.add(rec)
    db.commit()


def list_networks(db: Session) -> list[NetworkGraph]:
    records = db.query(NetworkRecord).order_by(NetworkRecord.is_scenario.desc(), NetworkRecord.created_at.asc()).all()
    return [_record_to_network(r) for r in records]


def get_network_or_404(db: Session, network_id: str) -> NetworkRecord:
    rec = db.query(NetworkRecord).filter(NetworkRecord.id == network_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail=f"Network '{network_id}' not found.")
    return rec


def get_network(db: Session, network_id: str) -> NetworkGraph:
    return _record_to_network(get_network_or_404(db, network_id))


def create_network(db: Session, payload: NetworkCreate) -> NetworkGraph:
    try:
        nodes, edges = sync_node_adjacency(payload.nodes, payload.edges)
        build_nx_graph(nodes, edges)
    except GraphValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    nid = f"net-{uuid.uuid4().hex[:10]}"
    rec = NetworkRecord(
        id=nid,
        name=payload.name,
        description=payload.description,
        is_scenario=False,
        nodes_json=json.dumps([n.model_dump() for n in nodes]),
        edges_json=json.dumps([e.model_dump() for e in edges]),
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return _record_to_network(rec)


def update_network(db: Session, network_id: str, payload: NetworkUpdate) -> NetworkGraph:
    rec = get_network_or_404(db, network_id)
    current = _record_to_network(rec)
    nodes = payload.nodes if payload.nodes is not None else current.nodes
    edges = payload.edges if payload.edges is not None else current.edges
    try:
        nodes, edges = sync_node_adjacency(nodes, edges)
        build_nx_graph(nodes, edges)
    except GraphValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    if payload.name is not None:
        rec.name = payload.name
    if payload.description is not None:
        rec.description = payload.description
    rec.nodes_json = json.dumps([n.model_dump() for n in nodes])
    rec.edges_json = json.dumps([e.model_dump() for e in edges])
    db.commit()
    db.refresh(rec)
    return _record_to_network(rec)


def delete_network(db: Session, network_id: str) -> None:
    rec = get_network_or_404(db, network_id)
    if rec.is_scenario:
        raise HTTPException(status_code=400, detail="Predefined scenario networks cannot be deleted; reset them instead.")
    db.delete(rec)
    db.commit()


def add_node_to_network(db: Session, network_id: str, payload: NodeCreate) -> NetworkGraph:
    rec = get_network_or_404(db, network_id)
    net = _record_to_network(rec)
    raw_id = payload.id or f"svc_{uuid.uuid4().hex[:6]}"
    if any(n.id == raw_id for n in net.nodes):
        raise HTTPException(status_code=400, detail=f"Service node '{raw_id}' already exists.")
    new_node = ServiceNode(
        id=raw_id,
        name=payload.name,
        category=payload.category,
        criticality=payload.criticality,
        recovery_cost=payload.recovery_cost,
        recovery_time=payload.recovery_time,
        failure_threshold=payload.failure_threshold,
        degrade_threshold=payload.degrade_threshold,
        position=payload.position,
        description=payload.description,
    )
    nodes, edges = sync_node_adjacency(net.nodes + [new_node], net.edges)
    rec.nodes_json = json.dumps([n.model_dump() for n in nodes])
    rec.edges_json = json.dumps([e.model_dump() for e in edges])
    db.commit()
    db.refresh(rec)
    return _record_to_network(rec)


def remove_node_from_network(db: Session, network_id: str, node_id: str) -> NetworkGraph:
    rec = get_network_or_404(db, network_id)
    net = _record_to_network(rec)
    if not any(n.id == node_id for n in net.nodes):
        raise HTTPException(status_code=404, detail=f"Service node '{node_id}' not found.")
    remaining_nodes = [n for n in net.nodes if n.id != node_id]
    remaining_edges = [e for e in net.edges if e.source != node_id and e.target != node_id]
    nodes, edges = sync_node_adjacency(remaining_nodes, remaining_edges)
    rec.nodes_json = json.dumps([n.model_dump() for n in nodes])
    rec.edges_json = json.dumps([e.model_dump() for e in edges])
    db.commit()
    db.refresh(rec)
    return _record_to_network(rec)


def add_edge_to_network(db: Session, network_id: str, payload: EdgeCreate) -> NetworkGraph:
    rec = get_network_or_404(db, network_id)
    net = _record_to_network(rec)
    edge_id = f"e_{payload.source}__{payload.target}"
    new_edge = DependencyEdge(
        id=edge_id,
        source=payload.source,
        target=payload.target,
        dependency_type=payload.dependency_type,
        weight=payload.weight,
        threshold=payload.threshold,
        label=payload.label or payload.dependency_type,
    )
    try:
        nodes, edges = sync_node_adjacency(net.nodes, net.edges + [new_edge])
    except GraphValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    rec.nodes_json = json.dumps([n.model_dump() for n in nodes])
    rec.edges_json = json.dumps([e.model_dump() for e in edges])
    db.commit()
    db.refresh(rec)
    return _record_to_network(rec)


def remove_edge_from_network(db: Session, network_id: str, edge_id: str) -> NetworkGraph:
    rec = get_network_or_404(db, network_id)
    net = _record_to_network(rec)
    if not any(e.id == edge_id for e in net.edges):
        raise HTTPException(status_code=404, detail=f"Dependency edge '{edge_id}' not found.")
    remaining_edges = [e for e in net.edges if e.id != edge_id]
    nodes, edges = sync_node_adjacency(net.nodes, remaining_edges)
    rec.nodes_json = json.dumps([n.model_dump() for n in nodes])
    rec.edges_json = json.dumps([e.model_dump() for e in edges])
    db.commit()
    db.refresh(rec)
    return _record_to_network(rec)


def reset_network(db: Session, network_id: str) -> NetworkGraph:
    rec = get_network_or_404(db, network_id)
    if rec.scenario_key:
        for sc in get_predefined_scenarios():
            if sc["scenario_key"] == rec.scenario_key:
                nodes, edges = sync_node_adjacency(sc["nodes"], sc["edges"])
                rec.name = sc["name"]
                rec.description = sc["description"]
                rec.nodes_json = json.dumps([n.model_dump() for n in nodes])
                rec.edges_json = json.dumps([e.model_dump() for e in edges])
                db.commit()
                db.refresh(rec)
                return _record_to_network(rec)

    net = _record_to_network(rec)
    reset_nodes = [n.model_copy(update={"status": "healthy"}) for n in net.nodes]
    rec.nodes_json = json.dumps([n.model_dump() for n in reset_nodes])
    db.commit()
    db.refresh(rec)
    return _record_to_network(rec)


def load_scenario_into_network(db: Session, scenario_key: str) -> dict[str, Any]:
    scenarios = {s["scenario_key"]: s for s in get_predefined_scenarios()}
    if scenario_key not in scenarios:
        raise HTTPException(status_code=404, detail=f"Unknown scenario '{scenario_key}'.")
    sc = scenarios[scenario_key]
    rec = db.query(NetworkRecord).filter(NetworkRecord.id == sc["id"]).first()
    nodes, edges = sync_node_adjacency(sc["nodes"], sc["edges"])
    if not rec:
        rec = NetworkRecord(
            id=sc["id"],
            name=sc["name"],
            description=sc["description"],
            scenario_key=sc["scenario_key"],
            is_scenario=True,
            nodes_json=json.dumps([n.model_dump() for n in nodes]),
            edges_json=json.dumps([e.model_dump() for e in edges]),
        )
        db.add(rec)
    else:
        rec.name = sc["name"]
        rec.description = sc["description"]
        rec.nodes_json = json.dumps([n.model_dump() for n in nodes])
        rec.edges_json = json.dumps([e.model_dump() for e in edges])
    db.commit()
    db.refresh(rec)
    return {
        "network": _record_to_network(rec),
        "default_seed_failure": sc["default_seed_failure"],
    }


def _record_to_simulation(rec: SimulationRecord) -> SimulationResponse:
    return SimulationResponse(
        id=rec.id,
        network_id=rec.network_id,
        network_name=rec.network_name,
        initial_failed_nodes=json.loads(rec.initial_failures_json),
        initial_degraded_nodes=json.loads(rec.initial_degraded_json),
        config=SimulationConfig(**json.loads(rec.config_json)),
        steps=[SimulationStepSnapshot(**s) for s in json.loads(rec.steps_json)],
        event_log=[PropagationEvent(**e) for e in json.loads(rec.event_log_json)],
        final_states=json.loads(rec.final_states_json),
        impact_metrics=ImpactMetrics(**json.loads(rec.impact_metrics_json)),
        explanation=ExplanationOutput(**json.loads(rec.explanation_json)),
        created_at=rec.created_at,
    )


def execute_simulation(db: Session, req: SimulationRequest) -> SimulationResponse:
    net = get_network(db, req.network_id)
    try:
        steps, event_log, final_states = run_failure_propagation(
            nodes=net.nodes,
            edges=net.edges,
            initial_failed_nodes=req.initial_failed_nodes,
            initial_degraded_nodes=req.initial_degraded_nodes,
            config=req.config,
        )
    except GraphValidationError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc

    impact = calculate_impact_metrics(net.nodes, net.edges, steps, event_log, final_states)
    if req.include_explanation:
        explanation = generate_explanation(
            network_name=net.name,
            nodes=net.nodes,
            edges=net.edges,
            initial_failed_nodes=req.initial_failed_nodes,
            event_log=event_log,
            impact=impact,
        )
    else:
        explanation = ExplanationOutput(
            source="deterministic_engine",
            summary="Explanation skipped by request flag.",
            propagation_reasoning="",
            critical_components=[],
            recovery_recommendation="",
            trade_offs=[],
            resilience_suggestions=[],
        )

    sim_id = f"sim-{uuid.uuid4().hex[:10]}"
    rec = SimulationRecord(
        id=sim_id,
        network_id=net.id,
        network_name=net.name,
        initial_failures_json=json.dumps(req.initial_failed_nodes),
        initial_degraded_json=json.dumps(req.initial_degraded_nodes),
        config_json=json.dumps(req.config.model_dump()),
        steps_json=json.dumps([s.model_dump() for s in steps]),
        event_log_json=json.dumps([e.model_dump() for e in event_log]),
        final_states_json=json.dumps(final_states),
        impact_metrics_json=json.dumps(impact.model_dump()),
        explanation_json=json.dumps(explanation.model_dump()),
    )
    db.add(rec)
    db.commit()
    db.refresh(rec)
    return _record_to_simulation(rec)


def get_simulation(db: Session, sim_id: str) -> SimulationResponse:
    rec = db.query(SimulationRecord).filter(SimulationRecord.id == sim_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail=f"Simulation '{sim_id}' not found.")
    return _record_to_simulation(rec)


def list_simulations(db: Session, limit: int = 30) -> list[SimulationResponse]:
    recs = db.query(SimulationRecord).order_by(SimulationRecord.created_at.desc()).limit(limit).all()
    return [_record_to_simulation(r) for r in recs]


def run_single_recovery(db: Session, req: RecoveryRequest) -> RecoveryResult:
    net = get_network(db, req.network_id)
    if req.simulation_id:
        sim = get_simulation(db, req.simulation_id)
        if sim.network_id != req.network_id:
            raise HTTPException(status_code=400, detail="Simulation does not belong to specified network.")
        failed_states = sim.final_states
    else:
        if not req.initial_failed_nodes and not req.initial_degraded_nodes:
            raise HTTPException(
                status_code=400,
                detail="Provide either simulation_id or initial_failed_nodes/initial_degraded_nodes.",
            )
        try:
            _, _, failed_states = run_failure_propagation(
                net.nodes, net.edges, req.initial_failed_nodes, req.initial_degraded_nodes
            )
        except GraphValidationError as exc:
            raise HTTPException(status_code=400, detail=str(exc)) from exc

    return run_recovery_strategy(
        nodes=net.nodes,
        edges=net.edges,
        initial_failed_states=failed_states,
        strategy=req.strategy,
        budget=req.budget,
        time_limit=req.time_limit,
        available_teams=req.available_teams,
        priority_weights=req.priority_weights,
        seed=req.seed,
        stage_budgets=req.stage_budgets,
    )


def _select_winner(
    strategies: dict[RecoveryStrategyName, RecoveryResult],
    criterion: ComparisonCriterion,
) -> tuple[RecoveryStrategyName, str]:
    pref_rank = {"budget_optimized": 3, "highest_impact": 2, "random": 1}
    items = list(strategies.items())
    if criterion == "availability":
        best_k, best_v = max(
            items,
            key=lambda kv: (kv[1].final_system_availability, kv[1].services_restored, -kv[1].total_recovery_cost, pref_rank[kv[0]]),
        )
        return best_k, f"Highest final availability ({best_v.final_system_availability:.1f}%) with {best_v.services_restored} services restored."
    if criterion == "services_restored":
        best_k, best_v = max(
            items,
            key=lambda kv: (kv[1].services_restored, kv[1].final_system_availability, -kv[1].total_recovery_cost, pref_rank[kv[0]]),
        )
        return best_k, f"Restored the most services ({best_v.services_restored}/{best_v.initial_affected_count})."
    if criterion == "cost_efficiency":
        best_k, best_v = max(
            items,
            key=lambda kv: (kv[1].recovery_efficiency, kv[1].final_system_availability, pref_rank[kv[0]]),
        )
        return best_k, f"Highest recovery efficiency ({best_v.recovery_efficiency:.4f} availability pts per cost unit)."
    # duration
    best_k, best_v = min(
        items,
        key=lambda kv: (kv[1].recovery_duration if kv[1].services_restored > 0 else 1e9, -kv[1].final_system_availability, -pref_rank[kv[0]]),
    )
    return best_k, f"Fastest completion ({best_v.recovery_duration:.1f}h) restoring {best_v.services_restored} services."


def compare_recovery_strategies(db: Session, req: CompareStrategiesRequest) -> StrategyComparisonResponse:
    net = get_network(db, req.network_id)
    if req.simulation_id:
        sim = get_simulation(db, req.simulation_id)
        if sim.network_id != req.network_id:
            raise HTTPException(status_code=400, detail="Simulation does not belong to specified network.")
    else:
        if not req.initial_failed_nodes:
            raise HTTPException(
                status_code=400,
                detail="Provide either simulation_id or initial_failed_nodes.",
            )
        sim = execute_simulation(
            db,
            SimulationRequest(
                network_id=req.network_id,
                initial_failed_nodes=req.initial_failed_nodes,
                initial_degraded_nodes=req.initial_degraded_nodes,
                include_explanation=False,
            ),
        )

    strategies: dict[RecoveryStrategyName, RecoveryResult] = {}
    for s_name in ("random", "highest_impact", "budget_optimized"):
        strategies[s_name] = run_recovery_strategy(
            nodes=net.nodes,
            edges=net.edges,
            initial_failed_states=dict(sim.final_states),
            strategy=s_name,
            budget=req.budget,
            time_limit=req.time_limit,
            available_teams=req.available_teams,
            priority_weights=req.priority_weights,
            seed=req.seed,
        )

    winner_key, winner_reason = _select_winner(strategies, req.criterion)

    explanation = generate_explanation(
        network_name=net.name,
        nodes=net.nodes,
        edges=net.edges,
        initial_failed_nodes=sim.initial_failed_nodes,
        event_log=sim.event_log,
        impact=sim.impact_metrics,
        strategies=strategies,
        winner_strategy=winner_key,
    )

    exp_id: str | None = None
    if req.save_experiment:
        exp_id = f"exp-{uuid.uuid4().hex[:10]}"
        title = req.experiment_title or f"{net.name} — Budget {req.budget}"
        exp_rec = ExperimentRecord(
            id=exp_id,
            title=title,
            network_id=net.id,
            network_name=net.name,
            scenario_key=net.scenario_key,
            research_question=req.research_question,
            simulation_id=sim.id,
            initial_failures_json=json.dumps(sim.initial_failed_nodes),
            budget=req.budget,
            time_limit=req.time_limit,
            available_teams=req.available_teams,
            priority_weights_json=json.dumps(req.priority_weights.model_dump()),
            strategies_json=json.dumps({k: v.model_dump() for k, v in strategies.items()}),
            winner_criterion=req.criterion,
            winner_strategy=winner_key,
            impact_metrics_json=json.dumps(sim.impact_metrics.model_dump()),
            explanation_json=json.dumps(explanation.model_dump()),
            notes=req.notes,
        )
        db.add(exp_rec)
        db.commit()

    return StrategyComparisonResponse(
        experiment_id=exp_id,
        network_id=net.id,
        network_name=net.name,
        simulation_id=sim.id,
        initial_failed_nodes=sim.initial_failed_nodes,
        budget=req.budget,
        time_limit=req.time_limit,
        available_teams=req.available_teams,
        criterion=req.criterion,
        winner_strategy=winner_key,
        winner_reason=winner_reason,
        impact_metrics=sim.impact_metrics,
        strategies=strategies,
        explanation=explanation,
    )


def compare_greedy_and_backward(
    db: Session,
    req: BackwardRecoveryComparisonRequest,
) -> BackwardRecoveryComparisonResponse:
    """Run the existing greedy baseline and backward planner on identical inputs."""
    net = get_network(db, req.network_id)
    if req.simulation_id:
        sim = get_simulation(db, req.simulation_id)
        if sim.network_id != req.network_id:
            raise HTTPException(status_code=400, detail="Simulation does not belong to specified network.")
    else:
        if not req.initial_failed_nodes and not req.initial_degraded_nodes:
            raise HTTPException(
                status_code=400,
                detail="Provide either simulation_id or initial_failed_nodes/initial_degraded_nodes.",
            )
        sim = execute_simulation(
            db,
            SimulationRequest(
                network_id=req.network_id,
                initial_failed_nodes=req.initial_failed_nodes,
                initial_degraded_nodes=req.initial_degraded_nodes,
                include_explanation=False,
            ),
        )

    affected_count = sum(
        state in ("failed", "degraded") for state in sim.final_states.values()
    )
    if req.stage_budgets:
        stage_budgets = req.stage_budgets
    else:
        stage_count = max(affected_count, 1)
        stage_budgets = [
            round(req.budget * stage / stage_count, 4)
            for stage in range(1, stage_count + 1)
        ]
        if stage_budgets:
            stage_budgets[-1] = req.budget

    shared_inputs = {
        "nodes": net.nodes,
        "edges": net.edges,
        "initial_failed_states": dict(sim.final_states),
        "budget": req.budget,
        "time_limit": req.time_limit,
        "available_teams": req.available_teams,
        "priority_weights": req.priority_weights,
        "seed": req.seed,
        "stage_budgets": stage_budgets,
    }
    strategies = {
        "highest_impact": run_recovery_strategy(
            strategy="highest_impact",
            **shared_inputs,
        ),
        "backward_recovery": run_recovery_strategy(
            strategy="backward_recovery",
            **shared_inputs,
        ),
    }
    winner = max(
        strategies,
        key=lambda strategy: (
            strategies[strategy].final_weighted_availability,
            strategies[strategy].services_restored,
            -strategies[strategy].total_recovery_cost,
        ),
    )
    explanation = generate_explanation(
        network_name=net.name,
        nodes=net.nodes,
        edges=net.edges,
        initial_failed_nodes=sim.initial_failed_nodes,
        event_log=sim.event_log,
        impact=sim.impact_metrics,
        strategies=strategies,
        winner_strategy=winner,
    )

    experiment_id: str | None = None
    if req.save_experiment:
        experiment_id = f"exp-{uuid.uuid4().hex[:10]}"
        exp_record = ExperimentRecord(
            id=experiment_id,
            title=req.experiment_title or f"{net.name} (Greedy vs Backward Recovery)",
            network_id=net.id,
            network_name=net.name,
            scenario_key=net.scenario_key,
            research_question="backward_recovery",
            simulation_id=sim.id,
            initial_failures_json=json.dumps(sim.initial_failed_nodes),
            budget=req.budget,
            time_limit=req.time_limit,
            available_teams=req.available_teams,
            priority_weights_json=json.dumps(req.priority_weights.model_dump()),
            strategies_json=json.dumps({key: value.model_dump() for key, value in strategies.items()}),
            winner_criterion="weighted_availability",
            winner_strategy=winner,
            impact_metrics_json=json.dumps(sim.impact_metrics.model_dump()),
            explanation_json=json.dumps(explanation.model_dump()),
            notes=req.notes,
        )
        db.add(exp_record)
        db.commit()

    return BackwardRecoveryComparisonResponse(
        experiment_id=experiment_id,
        network_id=net.id,
        network_name=net.name,
        simulation_id=sim.id,
        initial_failed_nodes=sim.initial_failed_nodes,
        budget=req.budget,
        stage_budgets=stage_budgets,
        time_limit=req.time_limit,
        available_teams=req.available_teams,
        seed=req.seed,
        impact_metrics=sim.impact_metrics,
        strategies=strategies,
        explanation=explanation,
    )


def _record_to_experiment(rec: ExperimentRecord) -> ExperimentSummary:
    return ExperimentSummary(
        id=rec.id,
        title=rec.title,
        network_id=rec.network_id,
        network_name=rec.network_name,
        scenario_key=rec.scenario_key,
        research_question=rec.research_question,
        simulation_id=rec.simulation_id,
        initial_failures=json.loads(rec.initial_failures_json),
        budget=rec.budget,
        time_limit=rec.time_limit,
        available_teams=rec.available_teams,
        winner_criterion=rec.winner_criterion,
        winner_strategy=rec.winner_strategy,
        impact_metrics=ImpactMetrics(**json.loads(rec.impact_metrics_json)),
        strategies=json.loads(rec.strategies_json),
        explanation=ExplanationOutput(**json.loads(rec.explanation_json)),
        notes=rec.notes,
        created_at=rec.created_at,
    )


def list_experiments(db: Session, limit: int = 100) -> list[ExperimentSummary]:
    recs = db.query(ExperimentRecord).order_by(ExperimentRecord.created_at.desc()).limit(limit).all()
    return [_record_to_experiment(r) for r in recs]


def get_experiment(db: Session, exp_id: str) -> ExperimentSummary:
    rec = db.query(ExperimentRecord).filter(ExperimentRecord.id == exp_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail=f"Experiment '{exp_id}' not found.")
    return _record_to_experiment(rec)


def delete_experiment(db: Session, exp_id: str) -> None:
    rec = db.query(ExperimentRecord).filter(ExperimentRecord.id == exp_id).first()
    if not rec:
        raise HTTPException(status_code=404, detail=f"Experiment '{exp_id}' not found.")
    db.delete(rec)
    db.commit()


def export_experiments_csv(experiments: list[ExperimentSummary]) -> str:
    output = io.StringIO()
    writer = csv.writer(output)
    writer.writerow([
        "experiment_id",
        "title",
        "created_at",
        "network_name",
        "research_question",
        "initial_failures",
        "affected_services",
        "failed_services",
        "degraded_services",
        "initial_availability_pct",
        "budget",
        "time_limit",
        "available_teams",
        "winner_criterion",
        "winner_strategy",
        "strategy",
        "services_restored",
        "final_system_availability_pct",
        "final_weighted_availability_pct",
        "total_recovery_cost",
        "remaining_budget",
        "recovery_duration_hours",
        "recovery_efficiency",
    ])
    for exp in experiments:
        strategy_names = [
            name
            for name in ("random", "highest_impact", "budget_optimized", "backward_recovery")
            if name in exp.strategies
        ]
        for s_name in strategy_names:
            strat = exp.strategies.get(s_name, {})
            writer.writerow([
                exp.id,
                exp.title,
                exp.created_at.isoformat(),
                exp.network_name,
                exp.research_question or "",
                ";".join(exp.initial_failures),
                exp.impact_metrics.affected_services,
                exp.impact_metrics.failed_services,
                exp.impact_metrics.degraded_services,
                exp.impact_metrics.effective_availability_pct,
                exp.budget,
                exp.time_limit,
                exp.available_teams,
                exp.winner_criterion,
                exp.winner_strategy,
                s_name,
                strat.get("services_restored", 0),
                strat.get("final_system_availability", 0),
                strat.get("final_weighted_availability", 0),
                strat.get("total_recovery_cost", 0),
                strat.get("remaining_budget", 0),
                strat.get("recovery_duration", 0),
                strat.get("recovery_efficiency", 0),
            ])
    return output.getvalue()


def run_research_sweep(db: Session, req: ResearchSweepRequest) -> ResearchSweepResponse:
    net = get_network(db, req.network_id)
    G = build_nx_graph(net.nodes, net.edges)
    runs: list[dict[str, Any]] = []

    rq_titles = {
        "RQ1": "RQ1: How does the failure of highly connected services influence overall system availability?",
        "RQ2": "RQ2: Does impact-based recovery outperform random recovery?",
        "RQ3": "RQ3: How does a limited recovery budget affect system restoration?",
        "RQ4": "RQ4: Can dependency-aware recovery improve system resilience?",
    }

    if req.research_question == "RQ1":
        # Compare failure impact across nodes ordered by out-degree (connectivity)
        nodes_by_degree = sorted(
            net.nodes,
            key=lambda n: (G.out_degree(n.id), n.criticality),
            reverse=True,
        )
        sample_nodes = [nodes_by_degree[0], nodes_by_degree[len(nodes_by_degree) // 3], nodes_by_degree[2 * len(nodes_by_degree) // 3], nodes_by_degree[-1]]
        seen = set()
        for node in sample_nodes:
            if node.id in seen:
                continue
            seen.add(node.id)
            steps, evs, states = run_failure_propagation(net.nodes, net.edges, [node.id])
            imp = calculate_impact_metrics(net.nodes, net.edges, steps, evs, states)
            runs.append({
                "label": node.name,
                "node_id": node.id,
                "direct_dependents": G.out_degree(node.id),
                "criticality": node.criticality,
                "affected_services": imp.affected_services,
                "failed_services": imp.failed_services,
                "availability_pct": imp.effective_availability_pct,
                "weighted_availability_pct": imp.weighted_availability_pct,
                "propagation_depth": imp.propagation_depth,
                "estimated_impact": imp.total_estimated_impact,
            })
        baseline_summary = (
            f"Tested {len(runs)} single-service failures across connectivity tiers in '{net.name}'. "
            f"Most connected tested node '{runs[0]['label']}' ({runs[0]['direct_dependents']} direct dependents) "
            f"reduced availability to {runs[0]['availability_pct']}% vs {runs[-1]['availability_pct']}% for '{runs[-1]['label']}'."
        )
    else:
        seed_nodes = req.initial_failed_nodes
        if not seed_nodes:
            # Pick highest out-degree root node
            top_node = max(net.nodes, key=lambda n: (G.out_degree(n.id), n.criticality))
            seed_nodes = [top_node.id]
        steps, evs, failed_states = run_failure_propagation(net.nodes, net.edges, seed_nodes)
        imp = calculate_impact_metrics(net.nodes, net.edges, steps, evs, failed_states)

        for b in sorted(req.budgets):
            res_map = {}
            for s_name in ("random", "highest_impact", "budget_optimized"):
                res_map[s_name] = run_recovery_strategy(
                    nodes=net.nodes,
                    edges=net.edges,
                    initial_failed_states=dict(failed_states),
                    strategy=s_name,
                    budget=b,
                    time_limit=req.time_limit,
                    available_teams=req.available_teams,
                    priority_weights=PriorityWeights(),
                    seed=req.seed,
                )
            runs.append({
                "label": f"Budget {b:.0f}",
                "budget": b,
                "initial_availability_pct": imp.effective_availability_pct,
                "affected_services": imp.affected_services,
                "random_availability": res_map["random"].final_system_availability,
                "highest_impact_availability": res_map["highest_impact"].final_system_availability,
                "budget_optimized_availability": res_map["budget_optimized"].final_system_availability,
                "random_restored": res_map["random"].services_restored,
                "highest_impact_restored": res_map["highest_impact"].services_restored,
                "budget_optimized_restored": res_map["budget_optimized"].services_restored,
                "random_cost": res_map["random"].total_recovery_cost,
                "highest_impact_cost": res_map["highest_impact"].total_recovery_cost,
                "budget_optimized_cost": res_map["budget_optimized"].total_recovery_cost,
            })

        last = runs[-1]
        baseline_summary = (
            f"Evaluated {len(runs)} budget level(s) on '{net.name}' after failing {', '.join(seed_nodes)} "
            f"(initial availability {imp.effective_availability_pct}%). At budget {last['budget']:.0f}: "
            f"Random={last['random_availability']}%, Highest Impact={last['highest_impact_availability']}%, "
            f"Budget-Optimized={last['budget_optimized_availability']}%."
        )

    return ResearchSweepResponse(
        research_question=req.research_question,
        question_title=rq_titles[req.research_question],
        network_id=net.id,
        network_name=net.name,
        runs=runs,
        baseline_summary=baseline_summary,
        methodology_summary=(
            "Every comparison executes deterministic NetworkX failure propagation followed by identical deep-copied "
            "starting failure snapshots across Random (seeded), Highest Impact First, and Budget-Aware Lookahead strategies."
        ),
        limitations=[
            "Service metrics (criticality, cost, duration) are simulated model parameters, not live telemetry.",
            "Static dependency weights and thresholds do not model dynamic traffic autoscaling or transient retries.",
            "Budget-Aware Optimization uses bounded lookahead beam search for larger failure sets rather than exhaustive MIP.",
        ],
    )
