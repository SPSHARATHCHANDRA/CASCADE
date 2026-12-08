# Limitations and Future Work — CASCADE

## Current Limitations
1. **Simulated Model Parameters**: Service criticality, recovery costs, restoration times, and dependency weights are synthetic modeling inputs rather than measurements collected from live production telemetry.
2. **Heuristic Recovery Planning on Larger Outages**: While Budget-Aware Optimization explores exact topological prefixes for small failure sets ($\le 8$ affected nodes), larger failure sets use a bounded lookahead beam search (`beam_width = 20`) and heuristic parallel team dispatch; global mathematical optimality is therefore not guaranteed for large graphs.
3. **Static Dependency Semantics**: The simulator models deterministic discrete waves without stochastic retry storms, dynamic autoscaling, load-shedding backpressure, or time-varying traffic demand.
4. **Cyclic Mandatory Dependencies**: Failure propagation handles cycles safely via monotonic severity convergence, but if a mutual cycle of mandatory dependencies fails simultaneously, no node in the cycle satisfies acyclic prerequisites on its own without manual bootstrap intervention.
5. **Single-User Local Persistence**: SQLite is configured for single-node local research and demonstration use without multi-tenant authentication.
6. **Backward Recovery Approximation**: The new backward planner uses a criticality-weighted service availability utility and existing typed dependency rules. Its cumulative-stage pruning and team schedule are heuristic; it is not the original paper's power-flow optimization, nor is mathematical equivalence or global optimality claimed. By default, comparison stage caps increase progressively to the total budget. Runtime measurements are machine-dependent.
7. **Paper Full-Text Availability**: The IEEE article is closed access from this environment. CASCADE documents the original problem from accessible bibliographic/abstract information and distinguishes it from this adaptation; it does not reconstruct the paper's exact mathematical constraints where they could not be verified.

## Future Work
- **Exact MIP / CP-SAT Solver Integration**: Optional OR-Tools CP-SAT backend for provably optimal parallel team scheduling on medium-to-large graphs.
- **Stochastic Monte Carlo Mode**: Probabilistic edge failure propagation and uncertain restoration durations with confidence intervals.
- **Cycle-Breaking Bootstrap Recovery**: Support temporary degraded/bootstrap states to break mutual dependency deadlocks in cyclic topologies.
- **Live Telemetry Ingestion**: Connectors for OpenTelemetry service maps and Prometheus health signals to import real dependency graphs.
- **Stage-Schedule Evaluation**: Compare user-calibrated budget release curves and recovery-stage definitions, and evaluate the backward heuristic against exact solvers when an appropriate objective and constraints are established.
