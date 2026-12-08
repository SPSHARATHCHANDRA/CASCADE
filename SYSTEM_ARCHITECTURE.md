# System Architecture — CASCADE

## 1. High-Level Overview

CASCADE separates deterministic graph simulation and persistence (Python/FastAPI/NetworkX/SQLite) from interactive visualization and playback (React/TypeScript/React Flow/Recharts).

```
┌───────────────────────────────────────────────────────────────────┐
│                    Frontend (React + Vite + Tailwind)             │
│  Overview | Network | Simulator | Impact | Recovery | Comparison  │
│                Experiment History | Research (RQ1–RQ4)            │
└───────────────────────────────┬───────────────────────────────────┘
                                │ REST JSON / CSV (/api/*)
┌───────────────────────────────▼───────────────────────────────────┐
│                    Backend API (FastAPI + Pydantic)               │
│  • Graph CRUD & Scenario Loader      • One-Click Demo Pipeline    │
│  • Failure Simulation Controller     • Research Sweep Runner      │
│  • Recovery & Strategy Comparator    • CSV Export Endpoint        │
│  • Greedy vs Backward Research Comparison                           │
├───────────────────────────────────────────────────────────────────┤
│                Simulation Core (Python + NetworkX + NumPy)        │
│  • graph_engine.py     • failure_engine.py   • impact_engine.py   │
│  • recovery_engine.py  • explainer.py (Gemini / Deterministic)    │
├───────────────────────────────────────────────────────────────────┤
│                 Persistence Layer (SQLAlchemy + SQLite)           │
│  • networks table      • simulations table   • experiments table  │
└───────────────────────────────────────────────────────────────────┘
```

## 2. Backend Module Structure (`backend/app/`)
- `database.py`: SQLAlchemy engine and session management backed by `cascade.db` (overridable via `CASCADE_DB_PATH`).
- `models.py`: ORM tables `NetworkRecord`, `SimulationRecord`, and `ExperimentRecord`.
- `schemas.py`: Pydantic v2 schemas enforcing strict validation (criticality bounds `[0, 1]`, positive recovery times, non-negative costs, self-loop prevention).
- `scenarios.py`: Three predefined 16-service simulated topologies (`ecommerce`, `cloud`, `smart_infra`).
- `simulation/graph_engine.py`: Constructs NetworkX `DiGraph`, validates edge references, syncs `dependencies` / `dependents` lists, and detects strongly connected component cycles.
- `simulation/failure_engine.py`: Wave-based fixed-point propagation over `mandatory`, `threshold`, and `optional` dependency edges.
- `simulation/impact_engine.py`: Computes strict availability, effective operational availability, criticality-weighted availability, blast radius impact score, and propagation depth.
- `simulation/recovery_engine.py`: Parallel team discrete-event recovery simulator with strict prerequisite verification, the existing three strategies, and an independent `backward_recovery` planner.
- `services.py` / `main.py`: `/api/recovery/compare-backward` runs the existing greedy `highest_impact` baseline and backward planner against the same failed-state snapshot, cumulative stage caps, and resource limits. Existing `/api/recovery/compare` remains unchanged.
- `simulation/explainer.py`: Optional Gemini REST client with deterministic rule-based fallback.
- `services.py` & `main.py`: Orchestration layer, FastAPI endpoints, and CORS configuration.

## 3. Frontend Structure (`frontend/src/`)
- `api/client.ts`: Typed REST client communicating via Vite proxy `/api`.
- `types/cascade.ts`: TypeScript types mirrored to backend Pydantic schemas.
- `components/`:
  - `Layout.tsx`: Persistent sidebar navigation, live backend status, One-Click Demo launcher.
  - `ServiceGraphCanvas.tsx`: Interactive React Flow graph canvas with custom service nodes, directed edge styling, zoom/pan, minimap, and drag-to-connect support.
  - `ExplanationCard.tsx` & `StatusBadge.tsx`: Structured explanation viewer and state indicators.
- `pages/`: 8 dedicated pages (`OverviewPage`, `NetworkPage`, `SimulatorPage`, `ImpactPage`, `RecoveryPage`, `ComparisonPage`, `HistoryPage`, `ResearchPage`).
- `ComparisonPage`: Displays measured baseline/backward schedules, cumulative stage-budget use, utility/availability progression, and backend execution time; `ResearchPage` documents the paper distinction and adaptation.
