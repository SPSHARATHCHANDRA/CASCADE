# Testing Report — CASCADE

## 1. Automated Backend Tests (`pytest`)
Executed via `backend\.venv\Scripts\python.exe -m pytest -q` against `backend/tests/test_cascade.py` (with an isolated temporary SQLite database):

| Test Case | Coverage | Result |
|---|---|---|
| `test_scenarios_have_at_least_15_services` | Verifies 3 predefined scenarios exist with $\ge 15$ services each | PASSED |
| `test_graph_creation_connections_and_deletion` | Network creation, node additions, directed edge linking, node deletion edge cleanup | PASSED |
| `test_invalid_graph_references_rejected` | Rejects dangling edge targets with HTTP `400` | PASSED |
| `test_failure_propagation_dependency_types` | Mandatory, threshold-weighted, and optional dependency propagation + availability metrics | PASSED |
| `test_cyclic_dependency_handling` | Cycle detection (`has_cycles=True`) and bounded deterministic convergence | PASSED |
| `test_recovery_prerequisites_budget_and_no_duplicates` | Enforces mandatory prerequisites, non-negative budget, and no duplicate actions across the existing strategies | PASSED |
| `test_backward_recovery_stage_budgets_and_greedy_schedule_difference` | Distinct greedy/backward schedules, cumulative stage caps, and zero-budget behavior | PASSED |
| `test_recovery_handles_mandatory_dependency_cycles_without_invalid_schedule` | Prevents unrecoverable mandatory cycles from producing invalid actions | PASSED |
| `test_backward_comparison_uses_identical_inputs_and_persists_results` | Same initial state and budget for both methods; validates stage budgets, persistence, CSV export, and invalid caps | PASSED |
| `test_strategy_comparison_identical_start_and_persistence` | Identical starting conditions across legacy strategies, SQLite persistence, and CSV export rows | PASSED |
| `test_api_error_handling_and_demo_and_research` | HTTP `404`/`400` handling, `/api/demo/run`, and `/api/research/sweep` | PASSED |

**Summary:** `11 passed in 4.00s`.

---

## 2. Automated Frontend Tests (`vitest`) & Build (`tsc -b && vite build`)
Executed in `frontend/` via `npm.cmd test` and `npm.cmd run build`:

| Check | Coverage | Result |
|---|---|---|
| `CASCADE Frontend App > renders CASCADE navigation and connects to backend status` | App mount, health/scenario/network fetch integration (mocked fetch) | PASSED |
| `CASCADE Frontend App > navigates across all 8 core pages cleanly` | Navigation including the recovery comparison and research page citation/content checks | PASSED |
| `tsc -b && vite build` | Strict TypeScript type-checking and Vite production bundle (`dist/`) | PASSED (0 errors) |

**Summary:** `2 passed` (1 test file); `tsc -b` and production bundle succeeded. Vite emitted its existing advisory that the main minified chunk exceeds 500 kB.

---

## 3. Live End-to-End Integration Check (`uvicorn` + `vite` proxy)
Started both `uvicorn app.main:app` (`127.0.0.1:8000`) and Vite dev server (`127.0.0.1:5173`) simultaneously and probed through the Vite `/api` proxy:
- `GET http://127.0.0.1:5173/api/health` → `{"status":"ok","service":"CASCADE Backend","version":"1.0.0"}`
- `POST http://127.0.0.1:5173/api/demo/run?scenario_key=ecommerce&budget=95` → `200 OK`, returned `winner_strategy: budget_optimized`, persisted experiment `exp-db3f7dfbec`
- `GET http://127.0.0.1:5173/api/experiments/exp-db3f7dfbec/export` → `200 OK` (CSV export)
- `GET http://127.0.0.1:5173/` → `200 OK` (Frontend HTML)

## 4. Known Test Scope Notes
- Frontend unit tests mock HTTP `fetch` and polyfill `ResizeObserver` in `jsdom`; live HTTP integration was verified via PowerShell probes against running FastAPI and Vite servers rather than headless Playwright browser automation.
- Backend `pytest` uses `BypassSandbox: true` on Windows because `asyncio` event loop creation inside the Windows AppContainer sandbox blocks `socket.socketpair()`.
