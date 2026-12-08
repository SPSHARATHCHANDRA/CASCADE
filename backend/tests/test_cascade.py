"""Comprehensive automated test suite for CASCADE backend."""

import asyncio
import csv
import io
import os
import tempfile
import httpx
import pytest

# Configure isolated temporary SQLite database before importing app
_tmp_db = tempfile.NamedTemporaryFile(suffix=".db", delete=False)
_tmp_db.close()
os.environ["CASCADE_DB_PATH"] = _tmp_db.name

from app.database import Base, SessionLocal, engine  # noqa: E402
from app.main import app  # noqa: E402
from app.schemas import DependencyEdge, PriorityWeights, ServiceNode, SimulationConfig  # noqa: E402
from app.services import seed_scenarios  # noqa: E402
from app.simulation.failure_engine import run_failure_propagation  # noqa: E402
from app.simulation.graph_engine import build_nx_graph, detect_cycles, sync_node_adjacency  # noqa: E402
from app.simulation.impact_engine import calculate_impact_metrics  # noqa: E402
from app.simulation.recovery_engine import run_recovery_strategy  # noqa: E402


class SyncASGITestClient:
    """Lightweight synchronous wrapper over httpx.ASGITransport (avoids Windows sandbox portal hang)."""

    def __init__(self, asgi_app):
        self._app = asgi_app

    def request(self, method: str, url: str, **kwargs) -> httpx.Response:
        async def _call():
            async with httpx.AsyncClient(
                transport=httpx.ASGITransport(app=self._app),
                base_url="http://testserver",
            ) as client:
                return await client.request(method, url, **kwargs)

        return asyncio.run(_call())

    def get(self, url: str, **kwargs) -> httpx.Response:
        return self.request("GET", url, **kwargs)

    def post(self, url: str, **kwargs) -> httpx.Response:
        return self.request("POST", url, **kwargs)

    def put(self, url: str, **kwargs) -> httpx.Response:
        return self.request("PUT", url, **kwargs)

    def delete(self, url: str, **kwargs) -> httpx.Response:
        return self.request("DELETE", url, **kwargs)


@pytest.fixture(scope="module")
def client():
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_scenarios(db)
    finally:
        db.close()
    return SyncASGITestClient(app)


def test_scenarios_have_at_least_15_services(client):
    resp = client.get("/api/scenarios")
    assert resp.status_code == 200
    scenarios = resp.json()
    assert len(scenarios) >= 3
    for sc in scenarios:
        assert sc["service_count"] >= 15


def test_graph_creation_connections_and_deletion(client):
    create_resp = client.post(
        "/api/networks",
        json={"name": "Test Topology", "description": "Unit test graph", "nodes": [], "edges": []},
    )
    assert create_resp.status_code == 201
    net = create_resp.json()
    nid = net["id"]

    # Add 3 nodes
    r1 = client.post(f"/api/networks/{nid}/nodes", json={"id": "db", "name": "DB", "category": "Data", "criticality": 0.9, "recovery_cost": 20, "recovery_time": 2})
    r2 = client.post(f"/api/networks/{nid}/nodes", json={"id": "api", "name": "API", "category": "Backend", "criticality": 0.8, "recovery_cost": 15, "recovery_time": 1.5})
    r3 = client.post(f"/api/networks/{nid}/nodes", json={"id": "ui", "name": "UI", "category": "Edge", "criticality": 0.6, "recovery_cost": 10, "recovery_time": 1})
    assert r1.status_code == 201
    assert r2.status_code == 201
    assert r3.status_code == 201

    # Connect db -> api (mandatory), api -> ui (optional)
    e1 = client.post(f"/api/networks/{nid}/edges", json={"source": "db", "target": "api", "dependency_type": "mandatory"})
    e2 = client.post(f"/api/networks/{nid}/edges", json={"source": "api", "target": "ui", "dependency_type": "optional"})
    assert e1.status_code == 201
    assert e2.status_code == 201
    graph = e2.json()
    assert len(graph["edges"]) == 2
    api_node = next(n for n in graph["nodes"] if n["id"] == "api")
    assert api_node["dependencies"] == ["db"]
    assert api_node["dependents"] == ["ui"]

    # Delete middle node removes attached edges cleanly
    del_resp = client.delete(f"/api/networks/{nid}/nodes/api")
    assert del_resp.status_code == 200
    after = del_resp.json()
    assert len(after["nodes"]) == 2
    assert len(after["edges"]) == 0


def test_invalid_graph_references_rejected(client):
    resp = client.post(
        "/api/networks",
        json={
            "name": "Invalid Graph",
            "nodes": [{"id": "a", "name": "A", "category": "Core"}],
            "edges": [{"id": "e1", "source": "a", "target": "missing"}],
        },
    )
    assert resp.status_code == 400


def test_failure_propagation_dependency_types():
    nodes = [
        ServiceNode(id="db", name="DB", category="Data", criticality=0.9, recovery_cost=20, recovery_time=2),
        ServiceNode(id="cache", name="Cache", category="Data", criticality=0.5, recovery_cost=10, recovery_time=1),
        ServiceNode(id="auth", name="Auth", category="Security", criticality=0.9, recovery_cost=15, recovery_time=2),
        ServiceNode(id="web", name="Web", category="Edge", criticality=0.7, recovery_cost=10, recovery_time=1, failure_threshold=0.5, degrade_threshold=0.25),
        ServiceNode(id="analytics", name="Analytics", category="Telemetry", criticality=0.3, recovery_cost=5, recovery_time=1),
    ]
    edges = [
        DependencyEdge(id="e1", source="db", target="auth", dependency_type="mandatory"),
        DependencyEdge(id="e2", source="auth", target="web", dependency_type="threshold", weight=0.7),
        DependencyEdge(id="e3", source="cache", target="web", dependency_type="threshold", weight=0.3),
        DependencyEdge(id="e4", source="auth", target="analytics", dependency_type="optional"),
    ]
    nodes, edges = sync_node_adjacency(nodes, edges)
    steps, events, states = run_failure_propagation(nodes, edges, ["db"])

    # db fails -> auth fails (mandatory) -> web fails (0.7 >= 0.5 threshold) & analytics degrades (optional)
    assert states["db"] == "failed"
    assert states["auth"] == "failed"
    assert states["web"] == "failed"
    assert states["analytics"] == "degraded"
    assert states["cache"] == "healthy"
    assert len(steps) >= 3

    impact = calculate_impact_metrics(nodes, edges, steps, events, states)
    assert impact.total_services == 5
    assert impact.healthy_services == 1
    assert impact.degraded_services == 1
    assert impact.failed_services == 3
    assert impact.affected_services == 4
    # effective availability: (1 + 0.5*1) / 5 = 30.0%
    assert impact.effective_availability_pct == 30.0


def test_cyclic_dependency_handling():
    nodes = [
        ServiceNode(id="a", name="Service A", category="Core"),
        ServiceNode(id="b", name="Service B", category="Core"),
        ServiceNode(id="c", name="Service C", category="Core"),
    ]
    edges = [
        DependencyEdge(id="e1", source="a", target="b", dependency_type="mandatory"),
        DependencyEdge(id="e2", source="b", target="c", dependency_type="mandatory"),
        DependencyEdge(id="e3", source="c", target="a", dependency_type="mandatory"),
    ]
    G = build_nx_graph(nodes, edges)
    has_cycles, cycle_nodes = detect_cycles(G)
    assert has_cycles is True
    assert cycle_nodes == ["a", "b", "c"]

    steps, events, states = run_failure_propagation(nodes, edges, ["a"], config=SimulationConfig(max_steps=10))
    assert states == {"a": "failed", "b": "failed", "c": "failed"}
    impact = calculate_impact_metrics(nodes, edges, steps, events, states)
    assert impact.has_cycles is True


def test_recovery_prerequisites_budget_and_no_duplicates():
    nodes = [
        ServiceNode(id="root", name="Root DB", category="Data", criticality=0.95, recovery_cost=25, recovery_time=2),
        ServiceNode(id="mid", name="Auth API", category="Security", criticality=0.85, recovery_cost=20, recovery_time=2),
        ServiceNode(id="leaf1", name="Checkout", category="Domain", criticality=0.9, recovery_cost=20, recovery_time=2),
        ServiceNode(id="leaf2", name="Metrics", category="Obs", criticality=0.3, recovery_cost=10, recovery_time=1),
    ]
    edges = [
        DependencyEdge(id="e1", source="root", target="mid", dependency_type="mandatory"),
        DependencyEdge(id="e2", source="mid", target="leaf1", dependency_type="mandatory"),
        DependencyEdge(id="e3", source="root", target="leaf2", dependency_type="mandatory"),
    ]
    nodes, edges = sync_node_adjacency(nodes, edges)
    _, _, failed_states = run_failure_propagation(nodes, edges, ["root"])
    assert all(st == "failed" for st in failed_states.values())

    budget = 50.0
    for strategy in ("random", "highest_impact", "budget_optimized"):
        res = run_recovery_strategy(
            nodes=nodes,
            edges=edges,
            initial_failed_states=dict(failed_states),
            strategy=strategy,  # type: ignore[arg-type]
            budget=budget,
            time_limit=12.0,
            available_teams=2,
            priority_weights=PriorityWeights(),
            seed=42,
        )
        assert res.remaining_budget >= 0.0
        assert res.total_recovery_cost <= budget + 1e-9
        assert res.invariants_verified["no_negative_budget"] is True
        assert res.invariants_verified["no_duplicate_actions"] is True
        assert res.invariants_verified["prerequisites_respected"] is True

        # Verify mid never starts before root ends, leaf1 never starts before mid ends
        act_map = {a.node_id: a for a in res.sequence}
        if "mid" in act_map:
            assert "root" in act_map
            assert act_map["mid"].start_time >= act_map["root"].end_time
        if "leaf1" in act_map:
            assert "mid" in act_map
            assert act_map["leaf1"].start_time >= act_map["mid"].end_time


def test_backward_recovery_stage_budgets_and_greedy_schedule_difference():
    nodes = [
        ServiceNode(
            id="critical",
            name="Critical Service",
            category="Core",
            criticality=0.95,
            recovery_cost=20,
            recovery_time=1,
        ),
        ServiceNode(
            id="efficient",
            name="Efficient Service",
            category="Core",
            criticality=0.8,
            recovery_cost=5,
            recovery_time=1,
        ),
    ]
    initial_states = {"critical": "failed", "efficient": "failed"}
    stage_budgets = [25.0, 25.0]

    greedy = run_recovery_strategy(
        nodes, [], initial_states, "highest_impact", 25, 4, 2, stage_budgets=stage_budgets
    )
    backward = run_recovery_strategy(
        nodes, [], initial_states, "backward_recovery", 25, 4, 2, stage_budgets=stage_budgets
    )

    assert greedy.sequence[0].node_id == "critical"
    assert backward.sequence[0].node_id == "efficient"
    assert greedy.total_recovery_cost <= 25
    assert backward.total_recovery_cost <= 25
    assert greedy.invariants_verified["stage_budgets_respected"] is True
    assert backward.invariants_verified["stage_budgets_respected"] is True
    assert all(point.restored_utility >= 0 for point in backward.timeline)
    assert backward.execution_time_seconds >= 0

    staged = run_recovery_strategy(
        nodes, [], initial_states, "highest_impact", 25, 4, 2, stage_budgets=[5.0, 25.0]
    )
    assert staged.total_recovery_cost <= 25
    assert staged.invariants_verified["stage_budgets_respected"] is True
    spent_by_stage = {
        stage: sum(action.cost for action in staged.sequence if action.stage == stage)
        for stage in range(1, 3)
    }
    assert spent_by_stage[1] <= 5.0
    assert sum(spent_by_stage.values()) <= 25.0

    no_budget = run_recovery_strategy(
        nodes, [], initial_states, "backward_recovery", 0, 4, 2, stage_budgets=[0.0, 0.0]
    )
    assert no_budget.sequence == []
    assert no_budget.invariants_verified["stage_budgets_respected"] is True


def test_recovery_handles_mandatory_dependency_cycles_without_invalid_schedule():
    nodes = [
        ServiceNode(id="a", name="A", category="Core"),
        ServiceNode(id="b", name="B", category="Core"),
    ]
    edges = [
        DependencyEdge(id="e1", source="a", target="b", dependency_type="mandatory"),
        DependencyEdge(id="e2", source="b", target="a", dependency_type="mandatory"),
    ]
    states = {"a": "failed", "b": "failed"}

    result = run_recovery_strategy(
        nodes,
        edges,
        states,
        "backward_recovery",
        budget=20,
        time_limit=4,
        available_teams=2,
    )

    assert result.sequence == []
    assert result.services_restored == 0
    assert result.invariants_verified["prerequisites_respected"] is True
    assert result.invariants_verified["stage_budgets_respected"] is True


def test_backward_comparison_uses_identical_inputs_and_persists_results(client):
    sim_resp = client.post(
        "/api/simulations",
        json={"network_id": "scenario-ecommerce", "initial_failed_nodes": ["user_db"]},
    )
    assert sim_resp.status_code == 201

    response = client.post(
        "/api/recovery/compare-backward",
        json={
            "network_id": "scenario-ecommerce",
            "simulation_id": sim_resp.json()["id"],
            "budget": 90,
            "time_limit": 16,
            "available_teams": 2,
            "seed": 42,
        },
    )

    assert response.status_code == 200
    comparison = response.json()
    assert set(comparison["strategies"]) == {"highest_impact", "backward_recovery"}
    assert comparison["stage_budgets"][-1] == comparison["budget"]
    assert comparison["strategies"]["highest_impact"]["initial_affected_count"] == comparison["strategies"]["backward_recovery"]["initial_affected_count"]
    for result in comparison["strategies"].values():
        assert result["total_recovery_cost"] <= comparison["budget"]
        assert result["invariants_verified"]["stage_budgets_respected"] is True
        assert result["execution_time_seconds"] >= 0

    experiment_id = comparison["experiment_id"]
    assert experiment_id is not None
    saved = client.get(f"/api/experiments/{experiment_id}")
    assert saved.status_code == 200
    assert set(saved.json()["strategies"]) == {"highest_impact", "backward_recovery"}
    csv_response = client.get(f"/api/experiments/{experiment_id}/export")
    assert csv_response.status_code == 200
    assert len(list(csv.reader(io.StringIO(csv_response.text)))) == 3

    invalid_stages = client.post(
        "/api/recovery/compare-backward",
        json={
            "network_id": "scenario-ecommerce",
            "simulation_id": sim_resp.json()["id"],
            "budget": 90,
            "stage_budgets": [60, 50],
        },
    )
    assert invalid_stages.status_code == 422


def test_strategy_comparison_identical_start_and_persistence(client):
    sim_resp = client.post(
        "/api/simulations",
        json={"network_id": "scenario-ecommerce", "initial_failed_nodes": ["user_db"]},
    )
    assert sim_resp.status_code == 201
    sim_data = sim_resp.json()
    assert sim_data["impact_metrics"]["affected_services"] >= 4

    cmp_resp = client.post(
        "/api/recovery/compare",
        json={
            "network_id": "scenario-ecommerce",
            "simulation_id": sim_data["id"],
            "budget": 90.0,
            "time_limit": 16.0,
            "available_teams": 2,
            "criterion": "availability",
            "save_experiment": True,
            "experiment_title": "Pytest E-Commerce Comparison",
        },
    )
    assert cmp_resp.status_code == 200
    cmp_data = cmp_resp.json()
    exp_id = cmp_data["experiment_id"]
    assert exp_id is not None

    strategies = cmp_data["strategies"]
    assert set(strategies.keys()) == {"random", "highest_impact", "budget_optimized"}
    initial_counts = {s["initial_affected_count"] for s in strategies.values()}
    assert len(initial_counts) == 1  # identical initial conditions

    # Verify DB persistence & CSV export
    exp_get = client.get(f"/api/experiments/{exp_id}")
    assert exp_get.status_code == 200
    assert exp_get.json()["title"] == "Pytest E-Commerce Comparison"

    csv_resp = client.get(f"/api/experiments/{exp_id}/export")
    assert csv_resp.status_code == 200
    assert "text/csv" in csv_resp.headers["content-type"]
    rows = list(csv.reader(io.StringIO(csv_resp.text)))
    assert len(rows) == 4  # header + 3 strategies


def test_api_error_handling_and_demo_and_research(client):
    assert client.get("/api/networks/nonexistent-id").status_code == 404
    assert client.post("/api/simulations", json={"network_id": "scenario-ecommerce", "initial_failed_nodes": ["missing_node"]}).status_code == 400
    assert client.post("/api/scenarios/unknown/load").status_code == 404

    demo_resp = client.post("/api/demo/run?scenario_key=cloud&budget=85")
    assert demo_resp.status_code == 200
    demo = demo_resp.json()
    assert demo["simulation"]["impact_metrics"]["affected_services"] > 0
    assert demo["comparison"]["winner_strategy"] in ("random", "highest_impact", "budget_optimized")

    rq_resp = client.post(
        "/api/research/sweep",
        json={"network_id": "scenario-smart-infra", "research_question": "RQ3", "budgets": [30, 60, 100]},
    )
    assert rq_resp.status_code == 200
    rq = rq_resp.json()
    assert len(rq["runs"]) == 3
