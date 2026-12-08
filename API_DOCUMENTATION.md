# API Documentation — CASCADE

Base URL (local development): `http://127.0.0.1:8000`
Interactive Swagger UI: `http://127.0.0.1:8000/docs`

## Health
- `GET /api/health` — Returns backend readiness (`{"status": "ok"}`).

## Scenarios & Networks
- `GET /api/scenarios` — Lists all predefined simulated scenarios.
- `POST /api/scenarios/{scenario_key}/load` — Resets and loads `ecommerce`, `cloud`, or `smart_infra`.
- `GET /api/networks` — Lists all stored networks.
- `POST /api/networks` — Creates a custom network (`201 Created`).
- `GET /api/networks/{network_id}` — Retrieves full nodes, edges, and computed `dependencies` / `dependents`.
- `PUT /api/networks/{network_id}` — Updates network metadata or topology.
- `DELETE /api/networks/{network_id}` — Deletes a custom network (`400` if predefined scenario).
- `POST /api/networks/{network_id}/nodes` — Adds a service node (`201 Created`).
- `DELETE /api/networks/{network_id}/nodes/{node_id}` — Deletes a service node and its attached edges.
- `POST /api/networks/{network_id}/edges` — Adds a directed dependency edge (`mandatory`, `optional`, or `threshold`).
- `DELETE /api/networks/{network_id}/edges/{edge_id}` — Removes a dependency edge.
- `POST /api/networks/{network_id}/reset` — Restores scenario defaults or resets node health to `healthy`.

## Failure Simulations
- `POST /api/simulations` — Runs NetworkX failure propagation, computes impact metrics, generates explanation, and persists to SQLite (`201 Created`).
- `GET /api/simulations` — Lists recent simulations.
- `GET /api/simulations/{sim_id}` — Retrieves a stored simulation.
- `GET /api/simulations/{sim_id}/logs` — Retrieves wave-by-wave propagation event logs.

## Recovery & Strategy Comparison
- `POST /api/recovery/run` — Runs a single recovery strategy (`random`, `highest_impact`, `budget_optimized`, or `backward_recovery`). The backward strategy accepts optional cumulative `stage_budgets`.
- `POST /api/recovery/compare` — Executes all three strategies on identical copies of the failed network, determines the winner by `criterion`, generates an explanation, and optionally persists an experiment.
- `POST /api/recovery/compare-backward` — Compares the existing greedy `highest_impact` baseline with the separate `backward_recovery` planner on identical input copies. Accepts `stage_budgets` as non-decreasing cumulative limits ending at `budget`; when omitted, progressive cumulative limits are generated across the affected-service count. Returns both schedules, availability/utility timelines, budget use, invariant checks, and measured execution time; optionally persists the experiment.

The backward comparison request has the same `network_id`, optional `simulation_id` or initial failure lists, `budget`, `time_limit`, `available_teams`, `priority_weights`, and `seed` controls as the existing recovery API. `stage_budgets` contains cumulative decision-stage caps, must be non-decreasing, and its last value must equal `budget`. A run with `simulation_id` uses the saved simulation's final state for both algorithms. Existing recovery routes retain their prior behavior when no stage budgets are provided.

## Experiments, Research & Demo
- `GET /api/experiments` — Lists persisted experiments.
- `GET /api/experiments/{exp_id}` — Retrieves an experiment by ID.
- `DELETE /api/experiments/{exp_id}` — Deletes an experiment.
- `GET /api/experiments/{exp_id}/export` — Downloads a single experiment as CSV.
- `GET /api/experiments/export/csv` — Downloads all saved experiments as CSV.
- `POST /api/research/sweep` — Executes `RQ1`, `RQ2`, `RQ3`, or `RQ4` parameter sweeps.
- `POST /api/demo/run?scenario_key=ecommerce&budget=95` — Executes the complete one-click demonstration pipeline.
