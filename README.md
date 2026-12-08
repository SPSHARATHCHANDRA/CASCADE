# CASCADE
**Intelligent Cascading Failure Simulation and Recovery Optimization Platform**

> *"Predict the impact. Optimise the recovery. Protect the system."*

CASCADE is a full-stack simulation and decision-support platform built for researching and demonstrating how component failures cascade through interconnected service dependency graphs—and how resource-constrained recovery strategies compare under identical outage conditions.

> **Simulation Notice:** All network topologies, component attributes, failure events, and restoration metrics in CASCADE are deterministic simulation outputs from graph models, not empirical production telemetry.

---

## Core Capabilities

- **Interactive Dependency Network Visualizer**: Inspect, zoom, pan, add/delete services, connect/unlink directed dependencies (`mandatory`, `threshold`, `optional`), reset topologies, and load 3 predefined 16-service scenarios.
- **Deterministic Cascading Failure Simulator**: NetworkX-based wave propagation with step-by-step playback (`Play`, `Pause`, `Step Back`, `Step Forward`, `Reset`), configurable thresholds, cycle detection, and full event logs.
- **Impact Analysis**: Real backend calculations for service health distribution, strict/effective/weighted availability, critical services affected, propagation depth, and before/after comparisons.
- **Resource-Constrained Recovery Optimizer & Strategy Comparison**: Compares three strategies on identical copies of the failed network under budget, time limit, and parallel team constraints:
  - **Strategy A**: Random Recovery (seeded baseline)
  - **Strategy B**: Highest Impact First (greedy criticality & blast-radius heuristic)
  - **Strategy C**: Budget-Aware Optimized Recovery (bounded lookahead beam-search planner)
- **Research-Inspired Recovery Comparison**: Runs the existing Highest Impact greedy baseline against a separate backward cumulative-budget recovery heuristic, with actual stage metrics, schedules, runtime, and saved experiments.
- **AI / Deterministic Explanation Engine**: Uses Gemini when `GEMINI_API_KEY` is configured, with a guaranteed rule-based deterministic explanation engine fallback that strictly interprets backend simulation outputs.
- **Research & Experiment History**: Repeatable RQ1–RQ4 experiment sweeps, SQLite persistence, and one-click CSV exports.

---

## Beginner-Friendly Local Setup (Windows)

### Prerequisites
- **Python 3.11+** (verified with Python 3.14)
- **Node.js 20+** and **npm**

### Option 1: One-Command Startup Script
From `d:\CASCADE`:
```bat
start_cascade.bat
```
Or in PowerShell:
```powershell
.\start_cascade.ps1
```

### Option 2: Manual Setup & Startup (Two Terminals)

#### Terminal 1 — Backend (FastAPI + SQLite)
```powershell
cd d:\CASCADE\backend
python -m venv .venv
.\.venv\Scripts\pip.exe install -r requirements.txt
.\.venv\Scripts\python.exe -m uvicorn app.main:app --host 127.0.0.1 --port 8000
```
API documentation will be available at `http://127.0.0.1:8000/docs`.

#### Terminal 2 — Frontend (React + Vite)
```powershell
cd d:\CASCADE\frontend
npm.cmd install
npm.cmd run dev
```
Open `http://localhost:5173` in your browser.

### Optional Gemini AI Configuration
To enable Gemini explanations (otherwise the deterministic explanation engine runs automatically):
```powershell
$env:GEMINI_API_KEY="your-api-key-here"
```

---

## Documentation Index
- [System Architecture](SYSTEM_ARCHITECTURE.md)
- [Research Methodology](RESEARCH_METHODOLOGY.md)
- [API Documentation](API_DOCUMENTATION.md)
- [User Guide](USER_GUIDE.md)
- [Testing Report](TESTING_REPORT.md)
- [Limitations and Future Work](LIMITATIONS_AND_FUTURE_WORK.md)
