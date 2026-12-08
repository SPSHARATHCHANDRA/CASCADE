# User Guide — CASCADE

## 1. Quick Start Demo
1. Start the backend and frontend (see [README.md](README.md)).
2. Open `http://localhost:5173`.
3. Click **One-Click Demo** in the top bar (or on any scenario card on the **Overview Dashboard**).
4. CASCADE automatically loads the topology, injects a root failure, runs NetworkX propagation, compares all three recovery strategies, saves the experiment, and displays the comparison charts and explanation.

## 2. Editing Dependency Networks
Navigate to **Dependency Network**:
- Click any node to view its criticality, recovery cost/time, upstream dependencies, and downstream dependents, or delete it.
- Click any edge to inspect its dependency type (`mandatory`, `threshold`, `optional`) and remove it.
- Use **Add Service Node** or **Connect Services** (or drag from a node's right handle to another node's left handle) to modify the graph.
- Use **Reset Network** or the scenario dropdown to restore clean topologies.

## 3. Running Step-by-Step Failure Simulations
Navigate to **Failure Simulator**:
1. Click one or more services to mark them as initial seed failures.
2. Optionally adjust failure/degradation threshold overrides.
3. Click **Run Cascading Failure**.
4. Use **Play / Pause / Step Back / Step Forward** to watch each propagation wave animate across nodes and edges while reading the **Propagation Event Log**.

## 4. Inspecting Impact & Optimizing Recovery
- **Impact Analysis**: Inspect service health distribution, propagation timeline, before-and-after table, and metric formulas.
- **Recovery Optimizer**: Tune **Budget**, **Time Limit**, **Teams**, and **Priority Weights** (`Crit`, `Deps`, `Cost`), then compute a detailed team-assigned recovery schedule.
- **Strategy Comparison**: Run **Random**, **Highest Impact First**, and **Budget-Aware Optimized** side-by-side, change budget constraints, and compare trajectories.
- **Research Comparison**: On **Strategy Comparison**, also run **Greedy vs Backward**. It compares the existing Highest Impact greedy baseline with the separate research-inspired backward planner using the same failure snapshot and resource limits. Set the total budget, time, teams, and number of cumulative-budget decision stages; inspect the actual schedules, stage budget use, availability, restored utility, and measured backend runtime. Runs are saved in Experiment History.
- **Experiment History**: Browse past experiments stored in SQLite and export individual or batch CSV reports.
- **Research & Methodology**: Run automated sweeps for `RQ1`–`RQ4` and export research tables to CSV.

The backward comparison is a heuristic adaptation for service dependencies, not an electrical power-flow model or a claim of equivalence to the paper's Max-R objective. The research section provides its formulas, pseudocode, source citation, limitations, and latest live comparison results.
