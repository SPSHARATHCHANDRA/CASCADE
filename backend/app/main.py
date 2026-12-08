"""FastAPI application entrypoint for CASCADE."""

from contextlib import asynccontextmanager
from fastapi import Depends, FastAPI, Query, Response
from fastapi.middleware.cors import CORSMiddleware
from sqlalchemy.orm import Session

from .database import Base, SessionLocal, engine, get_db
from .scenarios import get_predefined_scenarios
from .schemas import (
    BackwardRecoveryComparisonRequest,
    BackwardRecoveryComparisonResponse,
    CompareStrategiesRequest,
    EdgeCreate,
    ExperimentSummary,
    NetworkCreate,
    NetworkGraph,
    NetworkUpdate,
    NodeCreate,
    RecoveryRequest,
    RecoveryResult,
    ResearchSweepRequest,
    ResearchSweepResponse,
    SimulationRequest,
    SimulationResponse,
    StrategyComparisonResponse,
)
from .services import (
    add_edge_to_network,
    add_node_to_network,
    compare_recovery_strategies,
    compare_greedy_and_backward,
    create_network,
    delete_experiment,
    delete_network,
    execute_simulation,
    export_experiments_csv,
    get_experiment,
    get_network,
    get_simulation,
    list_experiments,
    list_networks,
    list_simulations,
    load_scenario_into_network,
    remove_edge_from_network,
    remove_node_from_network,
    reset_network,
    run_research_sweep,
    run_single_recovery,
    seed_scenarios,
    update_network,
)


@asynccontextmanager
async def lifespan(_app: FastAPI):
    Base.metadata.create_all(bind=engine)
    db = SessionLocal()
    try:
        seed_scenarios(db)
    finally:
        db.close()
    yield


app = FastAPI(
    title="CASCADE API",
    description="Intelligent Cascading Failure Simulation and Recovery Optimization Platform",
    version="1.0.0",
    lifespan=lifespan,
)

app.add_middleware(
    CORSMiddleware,
    allow_origins=["*"],
    allow_credentials=True,
    allow_methods=["*"],
    allow_headers=["*"],
)


@app.get("/api/health")
def health_check():
    return {"status": "ok", "service": "CASCADE Backend", "version": "1.0.0"}


# --- Scenarios ---
@app.get("/api/scenarios")
def get_scenarios():
    return [
        {
            "id": s["id"],
            "scenario_key": s["scenario_key"],
            "name": s["name"],
            "description": s["description"],
            "default_seed_failure": s["default_seed_failure"],
            "service_count": len(s["nodes"]),
            "edge_count": len(s["edges"]),
        }
        for s in get_predefined_scenarios()
    ]


@app.post("/api/scenarios/{scenario_key}/load")
def load_scenario(scenario_key: str, db: Session = Depends(get_db)):
    return load_scenario_into_network(db, scenario_key)


# --- Networks ---
@app.get("/api/networks", response_model=list[NetworkGraph])
def api_list_networks(db: Session = Depends(get_db)):
    return list_networks(db)


@app.post("/api/networks", response_model=NetworkGraph, status_code=201)
def api_create_network(payload: NetworkCreate, db: Session = Depends(get_db)):
    return create_network(db, payload)


@app.get("/api/networks/{network_id}", response_model=NetworkGraph)
def api_get_network(network_id: str, db: Session = Depends(get_db)):
    return get_network(db, network_id)


@app.put("/api/networks/{network_id}", response_model=NetworkGraph)
def api_update_network(network_id: str, payload: NetworkUpdate, db: Session = Depends(get_db)):
    return update_network(db, network_id, payload)


@app.delete("/api/networks/{network_id}", status_code=204)
def api_delete_network(network_id: str, db: Session = Depends(get_db)):
    delete_network(db, network_id)
    return Response(status_code=204)


@app.post("/api/networks/{network_id}/nodes", response_model=NetworkGraph, status_code=201)
def api_add_node(network_id: str, payload: NodeCreate, db: Session = Depends(get_db)):
    return add_node_to_network(db, network_id, payload)


@app.delete("/api/networks/{network_id}/nodes/{node_id}", response_model=NetworkGraph)
def api_delete_node(network_id: str, node_id: str, db: Session = Depends(get_db)):
    return remove_node_from_network(db, network_id, node_id)


@app.post("/api/networks/{network_id}/edges", response_model=NetworkGraph, status_code=201)
def api_add_edge(network_id: str, payload: EdgeCreate, db: Session = Depends(get_db)):
    return add_edge_to_network(db, network_id, payload)


@app.delete("/api/networks/{network_id}/edges/{edge_id}", response_model=NetworkGraph)
def api_delete_edge(network_id: str, edge_id: str, db: Session = Depends(get_db)):
    return remove_edge_from_network(db, network_id, edge_id)


@app.post("/api/networks/{network_id}/reset", response_model=NetworkGraph)
def api_reset_network(network_id: str, db: Session = Depends(get_db)):
    return reset_network(db, network_id)


# --- Failure Simulations ---
@app.post("/api/simulations", response_model=SimulationResponse, status_code=201)
def api_run_simulation(payload: SimulationRequest, db: Session = Depends(get_db)):
    return execute_simulation(db, payload)


@app.get("/api/simulations", response_model=list[SimulationResponse])
def api_list_simulations(limit: int = Query(default=25, ge=1, le=100), db: Session = Depends(get_db)):
    return list_simulations(db, limit=limit)


@app.get("/api/simulations/{sim_id}", response_model=SimulationResponse)
def api_get_simulation(sim_id: str, db: Session = Depends(get_db)):
    return get_simulation(db, sim_id)


@app.get("/api/simulations/{sim_id}/logs")
def api_get_simulation_logs(sim_id: str, db: Session = Depends(get_db)):
    sim = get_simulation(db, sim_id)
    return {
        "simulation_id": sim.id,
        "network_id": sim.network_id,
        "propagation_depth": sim.impact_metrics.propagation_depth,
        "event_log": sim.event_log,
    }


# --- Recovery & Strategy Comparison ---
@app.post("/api/recovery/run", response_model=RecoveryResult)
def api_run_recovery(payload: RecoveryRequest, db: Session = Depends(get_db)):
    return run_single_recovery(db, payload)


@app.post("/api/recovery/compare", response_model=StrategyComparisonResponse)
def api_compare_strategies(payload: CompareStrategiesRequest, db: Session = Depends(get_db)):
    return compare_recovery_strategies(db, payload)


@app.post(
    "/api/recovery/compare-backward",
    response_model=BackwardRecoveryComparisonResponse,
)
def api_compare_greedy_and_backward(
    payload: BackwardRecoveryComparisonRequest,
    db: Session = Depends(get_db),
):
    return compare_greedy_and_backward(db, payload)


# --- Experiments & CSV Export ---
@app.get("/api/experiments", response_model=list[ExperimentSummary])
def api_list_experiments(limit: int = Query(default=100, ge=1, le=500), db: Session = Depends(get_db)):
    return list_experiments(db, limit=limit)


@app.get("/api/experiments/export/csv")
def api_export_all_experiments(db: Session = Depends(get_db)):
    experiments = list_experiments(db, limit=500)
    csv_text = export_experiments_csv(experiments)
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": "attachment; filename=cascade_experiments.csv"},
    )


@app.get("/api/experiments/{exp_id}", response_model=ExperimentSummary)
def api_get_experiment(exp_id: str, db: Session = Depends(get_db)):
    return get_experiment(db, exp_id)


@app.delete("/api/experiments/{exp_id}", status_code=204)
def api_delete_experiment(exp_id: str, db: Session = Depends(get_db)):
    delete_experiment(db, exp_id)
    return Response(status_code=204)


@app.get("/api/experiments/{exp_id}/export")
def api_export_experiment(exp_id: str, db: Session = Depends(get_db)):
    exp = get_experiment(db, exp_id)
    csv_text = export_experiments_csv([exp])
    return Response(
        content=csv_text,
        media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename={exp_id}.csv"},
    )


# --- Research Sweeps & One-Click Demo ---
@app.post("/api/research/sweep", response_model=ResearchSweepResponse)
def api_research_sweep(payload: ResearchSweepRequest, db: Session = Depends(get_db)):
    return run_research_sweep(db, payload)


@app.post("/api/demo/run")
def api_run_one_click_demo(
    scenario_key: str = Query(default="ecommerce"),
    budget: float = Query(default=95.0, ge=10.0),
    db: Session = Depends(get_db),
):
    loaded = load_scenario_into_network(db, scenario_key)
    network: NetworkGraph = loaded["network"]
    seed_failure = loaded["default_seed_failure"]

    sim = execute_simulation(
        db,
        SimulationRequest(
            network_id=network.id,
            initial_failed_nodes=[seed_failure],
            include_explanation=True,
        ),
    )

    comparison = compare_recovery_strategies(
        db,
        CompareStrategiesRequest(
            network_id=network.id,
            simulation_id=sim.id,
            budget=budget,
            time_limit=16.0,
            available_teams=2,
            criterion="availability",
            save_experiment=True,
            experiment_title=f"Demo Run: {network.name} ({seed_failure} failure)",
            research_question="RQ4",
            notes="Automated one-click demonstration run.",
        ),
    )

    return {
        "network": network,
        "seed_failure": seed_failure,
        "simulation": sim,
        "comparison": comparison,
    }
