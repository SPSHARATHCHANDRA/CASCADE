# Research Methodology — CASCADE

## Research Objective
**"Comparative Evaluation of Resource-Constrained Recovery Strategies in Dependency-Based Systems."**

## Research Questions
- **RQ1**: How does the failure of highly connected services influence overall system availability?
- **RQ2**: Does impact-based recovery outperform random recovery?
- **RQ3**: How does a limited recovery budget affect system restoration?
- **RQ4**: Can dependency-aware recovery improve system resilience?

## 1. System & Dependency Graph Model
Each system is represented as a directed graph $G = (V, E)$, where each node $v \in V$ represents a service with attributes:
- Criticality $c_v \in [0, 1]$
- Recovery cost $k_v \ge 0$ and duration $d_v > 0$ (degraded services require $0.5 k_v$ cost and $0.5 d_v$ duration)
- Thresholds $\tau^{\text{deg}}_v, \tau^{\text{fail}}_v \in [0, 1]$

Directed edge $(u, v) \in E$ denotes that service $v$ depends on upstream provider $u$, typed as:
1. **Mandatory**: Failure of $u$ causes $v$ to fail; degradation of $u$ causes $v$ to degrade.
2. **Threshold**: Weighted failure load $\rho_v = \frac{\sum_{u \in F_v} w_{uv} + 0.5 \sum_{u \in D_v} w_{uv}}{\sum_{u \in T_v} w_{uv}}$ triggers degradation at $\tau^{\text{deg}}_v$ and failure at $\tau^{\text{fail}}_v$.
3. **Optional**: Disruption of $u$ degrades $v$ (by default without hard failure unless configured otherwise).

## 2. Deterministic Cascading Failure Propagation
Propagation proceeds in discrete waves $t = 0, 1, \dots, t_{\max}$ from seed failures. Node severity is monotonically non-decreasing (`healthy < degraded < failed`), guaranteeing fixed-point termination even when cycles are present.

## 3. Evaluation Metrics
- **Strict Availability (%)**: $\frac{|H|}{|V|} \times 100$
- **Effective Availability (%)**: $\frac{|H| + 0.5|D|}{|V|} \times 100$
- **Weighted Availability (%)**: $\frac{\sum_{v \in V} c_v \cdot s_v}{\sum_{v \in V} c_v} \times 100$, where $s_v \in \{1.0, 0.5, 0.0\}$
- **Total Estimated Impact**: $\sum_{v \in F \cup D} c_v \cdot \text{sev}_v \cdot (1 + 0.25 \cdot |\text{descendants}(v)|) \times 100$
- **Recovery Efficiency**: $\frac{\text{Availability Gain (\%)}}{\max(\text{Total Cost}, 1)}$

## 4. Recovery Strategy Experimental Controls
All three strategies start from **identical deep copies** of the post-failure state under identical `budget`, `time_limit`, and `available_teams` constraints. No service may begin recovery until all its mandatory upstream prerequisites are `healthy`.
- **Strategy A (Random)**: Seeded uniform selection among eligible feasible services.
- **Strategy B (Highest Impact First)**: Greedy selection weighted by criticality and reachable affected dependents.
- **Strategy C (Budget-Aware Optimized)**: Bounded lookahead beam-search planner (width 64 for $\le 8$ affected nodes, width 20 otherwise) maximizing post-recovery availability while unlocking downstream dependency chains within budget and time constraints.

## 5. Selected Paper and Attribution

**Diman Zad Tootaghaj, Novella Bartolini, Hana Khamfroush, Ting He, Nilanjan Ray Chaudhuri, and Thomas La Porta.** “Mitigation and Recovery From Cascading Failures in Interdependent Networks Under Uncertainty.” *IEEE Transactions on Control of Network Systems*, vol. 6, no. 2, pp. 501–514, 2019. DOI: [10.1109/TCNS.2018.2843168](https://doi.org/10.1109/TCNS.2018.2843168).

The paper's abstract describes interdependent power-grid and communication-network failures under uncertain or incomplete failure assessment. The authors propose mitigating an ongoing cascade through generation redispatch and load shedding, followed by recovery planning that maximizes total served electrical load. The paper's original Max-R-Greedy and Max-R-Backward algorithms and electrical-system model are the authors' contributions, not CASCADE implementations.

### Original problem and high-level formulation

At an abstract level, the paper's recovery objective is to maximize total load served over recovery intervention stages, subject to the original power/communication network operating constraints, uncertainty model, and resource constraints. This high-level statement is based on the accessible abstract; it is **not the paper's exact notation or complete constraint system**. The IEEE full text is closed access from this environment, so CASCADE does not invent or reproduce unverified equations. The paper's power-flow equations are not used in CASCADE.

At an algorithmic level, Max-R-Greedy makes recovery choices based on a stage-local value, while Max-R-Backward evaluates the combined consequences of decisions over multiple stages and can revise lower-value choices to honor earlier cumulative resource constraints. These descriptions summarize the paper's stated distinction; they do not imply that CASCADE's heuristic is equivalent to either original algorithm.

### Existing CASCADE greedy baseline (preserved)

The comparison baseline is `highest_impact`, not the existing `budget_optimized` strategy. For each currently prerequisite-ready candidate, the baseline computes:

$$
\text{score}(v)=w_c c_v+w_d\left(\frac{D_v+0.5\,d_v}{|V|}\right)2+
w_k\min(1,10/k_v)0.25
$$

where $D_v$ is the count of affected descendants, $d_v$ is the count of directly affected dependents, $k_v$ is the state-adjusted recovery cost, and $w_c,w_d,w_k$ are existing priority weights. It greedily chooses the largest score; ties favor lower cost and then shorter duration. It does not evaluate a full future recovery plan. The runner also requires available budget and a free team, enforces the time limit, and does not start mandatory-dependent work until its upstream services are healthy. Threshold prerequisites use the existing weighted failure ratio; optional links are non-blocking.

`budget_optimized` remains Strategy C: it uses the pre-existing bounded beam-search planning logic. It is intentionally not relabeled as the greedy baseline or replaced by this research comparison.

## 6. Engineering Gap and Service Adaptation

The paper's target is an uncertain interdependent electrical grid and communication/monitoring network. CASCADE models deterministic service failures on a directed graph, with service criticality, current health, typed dependencies, recovery cost, recovery duration, teams, and time limits. It has no electrical power-flow state, generation dispatch, load-shedding variable, uncertain failure assessment, or electrical load objective.

The minimum data required for this adaptation already exists in `ServiceNode` and `DependencyEdge`. CASCADE adds only cumulative stage-budget inputs and output measurements; it does not add new service attributes or database tables. Recovery stages represent ordered recovery decisions. At decision stage $t$, $B_t$ is the cumulative budget cap; caps are non-decreasing and the final cap equals the total budget. If the caller omits caps, the comparison generates progressive caps through the affected-service count.

### Adapted mathematical formulation

Let $G=(V,E)$ be the service graph. Each affected service $v$ is a recovery action candidate. Its cost is:

$$
k_v = \begin{cases}
\texttt{recovery\_cost}_v & \text{if failed}\\
0.5\,\texttt{recovery\_cost}_v & \text{if degraded}
\end{cases}
$$

Let $c_v$ be existing service criticality, $q_v=\max(c_v,0.05)$ (the same floor used by CASCADE's weighted availability), and $a_v(s)$ be the operational contribution in state $s$: 1 for healthy, 0.5 for degraded, and 0 for failed or recovering. Define normalized service utility:

$$
U(s)=\frac{\sum_{v\in V}q_v a_v(s)}{\sum_{v\in V}q_v}
$$

For candidate action $i$ and current plan $S$, the marginal utility is:

$$
\Delta U(i\mid S)=U(S\cup\{i\})-U(S), \quad
\text{value-density}(i\mid S)=\frac{\Delta U(i\mid S)}{k_i}
$$

For zero-cost actions, positive marginal utility is treated as highest value density. The implementation recalculates marginal utility after each plan change.

Let $y_{v,t}\in\{0,1\}$ indicate that action $v$ is assigned at decision stage $t$, and let $x_{v,t}$ be its operational state after that stage. Each service is recovered at most once:

$$
\sum_t y_{v,t}\le 1
$$

Cumulative recovery cost at every stage must fit the cumulative cap:

$$
\sum_{\tau=1}^{t}\sum_{v\in V} k_v y_{v,\tau}\le B_t,\qquad
0\le B_t\le B_{t+1},\qquad B_T=\text{total budget}
$$

The planning objective is cumulative restored utility across stages:

$$
\max \sum_{t=1}^{T}\bigl(U_t-U_0\bigr)
$$

This objective rewards utility restored earlier as well as utility restored by the final stage. It is an adaptation for CASCADE, not the paper's served-electrical-load objective.

Dependency feasibility is enforced by existing recovery rules:

- For a mandatory edge $u\to v$, $v$ cannot begin recovery until $u$ is healthy.
- For threshold edges, the existing weighted upstream failure ratio must be strictly below the target service's failure threshold.
- Optional edges do not block recovery.
- A service that cannot satisfy its prerequisites remains unavailable; a cycle of mandatory prerequisites can therefore prevent recovery without a bootstrap action.

The final schedule must also satisfy the existing team-capacity and recovery-time limits. The backward planner is a heuristic and does not claim global optimality.

### Algorithm pseudocode

```text
BACKWARD-RECOVERY(G, failed_state, total_budget, cumulative_caps):
    S <- empty plan
    while a prerequisite-ready action fits the total budget:
        choose action with greatest current marginal utility / cost
        append action to S and update the planning state

    while some stage prefix violates its cumulative cap:
        inspect stages from latest to earliest
        remove the lowest-value-density action in a violating prefix
        replay the plan, dropping actions whose prerequisites are no longer feasible
        recalculate action marginal values and prefix costs

    dispatch the remaining actions chronologically under team/time limits
    return the measured schedule and stage/availability metrics
```

### Comparison methodology and reproducibility

The research comparison endpoint runs:

A. **Existing greedy baseline:** `highest_impact`, retaining its existing score based on criticality, affected downstream dependents, and cost efficiency.

B. **Research-inspired backward planner:** a separate candidate-plan and backward-pruning implementation based on criticality-weighted service utility.

Both use the exact same network, post-simulation state, recovery costs, criticalities, total budget, cumulative stage caps, time limit, team count, priority weights, and seed. The new comparison endpoint returns actual stage schedules, total and stage budget use, availability and utility timeline values, final restored count, and measured backend execution time. Results can be persisted through the existing experiment JSON storage and CSV export.

Repeatable fixture used below: `scenario-ecommerce`, initial failure `user_db`, total budget 90, 16-hour time limit, 2 teams, seed 42. The comparison ran with an isolated temporary SQLite database, with stage caps generated deterministically over the 8 affected services. The values shown by the dashboard are backend results, not constants in the UI.

## 7. Original Contribution vs CASCADE Contribution

| Item | Source |
|---|---|
| Power-grid/communication-network cascading-failure problem under uncertainty | Tootaghaj et al. |
| Generation redispatch, load shedding, and total served electrical-load objective | Tootaghaj et al. |
| Max-R-Greedy and Max-R-Backward research algorithms | Tootaghaj et al. |
| Service criticality-weighted utility and existing health-state values | CASCADE adaptation |
| Mandatory/threshold/optional service prerequisite rules | Existing CASCADE model |
| Cumulative stage-budget API, backward pruning, service schedules, and measured results | CASCADE implementation |

The original paper's detailed mathematical model is not represented as a verified exact formula here because its full text was inaccessible during implementation. The high-level original objective above is intentionally distinguished from the complete, locally implemented service model.

## 8. Results and Interpretation

Observed backend comparison for the repeatable fixture above:

| Metric | Existing greedy (`highest_impact`) | Backward recovery |
|---|---:|---:|
| Services restored | 5 / 8 | 5 / 8 |
| Final effective availability | 81.25% | 81.25% |
| Final weighted availability | 78.08% | 78.16% |
| Final restored utility | 0.2696 | 0.2704 |
| Cumulative restored utility across recovery completions | 0.6296 | 0.6224 |
| Recovery cost | 90.00 | 82.00 |
| Budget utilization | 100.00% | 91.11% |
| Recovery duration | 10.75 h | 9.25 h |
| Measured backend execution time | 1.125 ms | 1.734 ms |
| Recovery order | notification → analytics → user_db → auth → payment | analytics → notification → user_db → auth → api_gateway |

Both methods restored the same number of services and reached the same effective availability in this run. The backward plan used less cost and had slightly higher final weighted availability, but its cumulative restored utility was lower and its measured runtime was higher. This single synthetic scenario does **not** establish overall superiority.

Effective availability after completed recovery actions was:

| Completion stage reported by scheduler | Greedy | Backward |
|---:|---:|---:|
| Initial | 56.25% | 56.25% |
| 2 | 62.50% | 62.50% |
| 4 | 68.75% | 68.75% |
| 8 | 75.00% | 75.00% |
| 8 | 81.25% | 81.25% |

The actual comparison endpoint also returns each point's weighted availability, cumulative restored utility, cumulative cost, action stage, and all invariant checks. Timeline points represent completed recovery events; the dashboard carries the latest completed value forward for decision stages with no completion yet. Runtime values above are one observed measurement and vary by host/run. The dashboard renders fresh API outputs; the table here records one real run for reproducibility, not a hardcoded application result.

Interpret results as scenario-specific. A different final availability, utility, service count, or runtime does not by itself establish general superiority. The comparison is an experiment on a deterministic synthetic service model, and conclusions must report the input topology, failure seed, budget schedule, and limits.
