"""Pydantic schemas for CASCADE API and simulation engine."""

from datetime import datetime
import math
from typing import Any, Literal
from pydantic import BaseModel, Field, field_validator, model_validator


HealthStatus = Literal["healthy", "degraded", "failed", "recovering"]
DependencyType = Literal["mandatory", "optional", "threshold"]
RecoveryStrategyName = Literal["random", "highest_impact", "budget_optimized", "backward_recovery"]
ComparisonCriterion = Literal["availability", "services_restored", "cost_efficiency", "duration"]


class Position(BaseModel):
    x: float = 0.0
    y: float = 0.0


class ServiceNode(BaseModel):
    id: str = Field(..., min_length=1, max_length=64)
    name: str = Field(..., min_length=1, max_length=120)
    category: str = Field(..., min_length=1, max_length=64)
    status: HealthStatus = "healthy"
    criticality: float = Field(default=0.5, ge=0.0, le=1.0)
    recovery_cost: float = Field(default=10.0, ge=0.0)
    recovery_time: float = Field(default=2.0, gt=0.0)
    failure_threshold: float = Field(default=0.5, ge=0.0, le=1.0)
    degrade_threshold: float = Field(default=0.25, ge=0.0, le=1.0)
    position: Position = Field(default_factory=Position)
    description: str = ""
    dependencies: list[str] = Field(default_factory=list)
    dependents: list[str] = Field(default_factory=list)


class DependencyEdge(BaseModel):
    id: str = Field(..., min_length=1, max_length=128)
    source: str = Field(..., min_length=1, max_length=64, description="Upstream dependency provider node ID")
    target: str = Field(..., min_length=1, max_length=64, description="Downstream dependent consumer node ID")
    dependency_type: DependencyType = "mandatory"
    weight: float = Field(default=1.0, gt=0.0, le=1.0)
    threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    label: str = ""

    @field_validator("target")
    @classmethod
    def prevent_self_loop(cls, v: str, info) -> str:
        if "source" in info.data and v == info.data["source"]:
            raise ValueError("Self-dependency edges (source == target) are not allowed")
        return v


class NetworkGraph(BaseModel):
    id: str
    name: str
    description: str = ""
    scenario_key: str | None = None
    is_scenario: bool = False
    nodes: list[ServiceNode]
    edges: list[DependencyEdge]
    created_at: datetime | None = None
    updated_at: datetime | None = None


class NetworkCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=200)
    description: str = ""
    nodes: list[ServiceNode] = Field(default_factory=list)
    edges: list[DependencyEdge] = Field(default_factory=list)


class NetworkUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=200)
    description: str | None = None
    nodes: list[ServiceNode] | None = None
    edges: list[DependencyEdge] | None = None


class NodeCreate(BaseModel):
    id: str | None = None
    name: str = Field(..., min_length=1, max_length=120)
    category: str = Field(default="Core Service", min_length=1, max_length=64)
    criticality: float = Field(default=0.6, ge=0.0, le=1.0)
    recovery_cost: float = Field(default=15.0, ge=0.0)
    recovery_time: float = Field(default=2.0, gt=0.0)
    failure_threshold: float = Field(default=0.5, ge=0.0, le=1.0)
    degrade_threshold: float = Field(default=0.25, ge=0.0, le=1.0)
    position: Position = Field(default_factory=Position)
    description: str = ""


class EdgeCreate(BaseModel):
    source: str = Field(..., min_length=1, max_length=64)
    target: str = Field(..., min_length=1, max_length=64)
    dependency_type: DependencyType = "mandatory"
    weight: float = Field(default=1.0, gt=0.0, le=1.0)
    threshold: float | None = Field(default=None, ge=0.0, le=1.0)
    label: str = ""


class SimulationConfig(BaseModel):
    degrade_threshold_override: float | None = Field(default=None, ge=0.0, le=1.0)
    fail_threshold_override: float | None = Field(default=None, ge=0.0, le=1.0)
    optional_degrades_only: bool = True
    max_steps: int = Field(default=50, ge=1, le=500)


class SimulationRequest(BaseModel):
    network_id: str = Field(..., min_length=1)
    initial_failed_nodes: list[str] = Field(..., min_length=1)
    initial_degraded_nodes: list[str] = Field(default_factory=list)
    config: SimulationConfig = Field(default_factory=SimulationConfig)
    include_explanation: bool = True


class PropagationEvent(BaseModel):
    step: int
    node_id: str
    node_name: str
    previous_state: HealthStatus
    new_state: HealthStatus
    triggered_by: list[str] = Field(default_factory=list)
    dependency_types: list[str] = Field(default_factory=list)
    reason: str
    affected_edge_ids: list[str] = Field(default_factory=list)


class SimulationStepSnapshot(BaseModel):
    step: int
    node_states: dict[str, HealthStatus]
    edge_states: dict[str, str]
    events: list[PropagationEvent]
    healthy_count: int
    degraded_count: int
    failed_count: int
    availability_pct: float


class HealthDistribution(BaseModel):
    healthy: int
    degraded: int
    failed: int
    recovering: int


class BeforeAfterComparison(BaseModel):
    before_healthy: int
    after_healthy: int
    before_availability_pct: float
    after_availability_pct: float
    availability_drop_pct: float
    before_weighted_availability_pct: float
    after_weighted_availability_pct: float


class ImpactMetrics(BaseModel):
    total_services: int
    healthy_services: int
    degraded_services: int
    affected_services: int
    failed_services: int
    available_services_pct: float
    effective_availability_pct: float
    weighted_availability_pct: float
    critical_services_affected: int
    critical_service_ids: list[str]
    total_estimated_impact: float
    propagation_depth: int
    propagation_sequence: list[PropagationEvent]
    health_distribution: HealthDistribution
    before_after: BeforeAfterComparison
    total_recovery_cost_needed: float
    has_cycles: bool = False
    cycle_nodes: list[str] = Field(default_factory=list)
    methodology_notes: dict[str, str] = Field(default_factory=dict)
    simulation_disclaimer: str = (
        "All values are deterministic outputs from the simulated dependency graph model, "
        "not empirical measurements from a live production environment."
    )


class ExplanationOutput(BaseModel):
    source: Literal["gemini", "deterministic_engine"]
    summary: str
    propagation_reasoning: str
    critical_components: list[str]
    recovery_recommendation: str
    trade_offs: list[str]
    resilience_suggestions: list[str]


class SimulationResponse(BaseModel):
    id: str
    network_id: str
    network_name: str
    initial_failed_nodes: list[str]
    initial_degraded_nodes: list[str]
    config: SimulationConfig
    steps: list[SimulationStepSnapshot]
    event_log: list[PropagationEvent]
    final_states: dict[str, HealthStatus]
    impact_metrics: ImpactMetrics
    explanation: ExplanationOutput
    created_at: datetime


class PriorityWeights(BaseModel):
    criticality: float = Field(default=0.45, ge=0.0, le=1.0)
    dependents: float = Field(default=0.35, ge=0.0, le=1.0)
    cost_efficiency: float = Field(default=0.20, ge=0.0, le=1.0)


class RecoveryRequest(BaseModel):
    network_id: str = Field(..., min_length=1)
    simulation_id: str | None = None
    initial_failed_nodes: list[str] = Field(default_factory=list)
    initial_degraded_nodes: list[str] = Field(default_factory=list)
    strategy: RecoveryStrategyName = "budget_optimized"
    budget: float = Field(default=100.0, ge=0.0)
    time_limit: float = Field(default=24.0, gt=0.0)
    available_teams: int = Field(default=2, ge=1, le=20)
    priority_weights: PriorityWeights = Field(default_factory=PriorityWeights)
    seed: int = 42
    stage_budgets: list[float] | None = None

    @field_validator("stage_budgets")
    @classmethod
    def validate_stage_budgets(cls, values: list[float] | None) -> list[float] | None:
        if values is not None and any(not math.isfinite(value) or value < 0 for value in values):
            raise ValueError("Stage budgets must be non-negative.")
        if values and any(left > right for left, right in zip(values, values[1:])):
            raise ValueError("Stage budgets must be cumulative and non-decreasing.")
        return values

    @model_validator(mode="after")
    def validate_final_stage_budget(self):
        if self.stage_budgets and abs(self.stage_budgets[-1] - self.budget) > 1e-6:
            raise ValueError("The final cumulative stage budget must equal the total budget.")
        return self


class RecoveryAction(BaseModel):
    order: int
    stage: int = 1
    node_id: str
    node_name: str
    previous_state: HealthStatus
    restored_state: HealthStatus
    cost: float
    duration: float
    start_time: float
    end_time: float
    team_id: int
    prerequisites_checked: list[str]
    score: float
    rationale: str


class RecoveryTimelinePoint(BaseModel):
    time: float
    stage: int = 0
    restored_count: int
    availability_pct: float
    weighted_availability_pct: float = 100.0
    restored_utility: float = 0.0
    cumulative_restored_utility: float = 0.0
    cumulative_cost: float


class RecoveryResult(BaseModel):
    strategy: RecoveryStrategyName
    strategy_label: str
    algorithm_note: str
    initial_affected_count: int
    services_restored: int
    restored_node_ids: list[str]
    unrestored_node_ids: list[str]
    total_recovery_cost: float
    remaining_budget: float
    recovery_duration: float
    final_system_availability: float
    final_weighted_availability: float
    availability_gain_pct: float
    recovery_efficiency: float
    budget_utilization_pct: float = 0.0
    final_restored_utility: float = 0.0
    cumulative_restored_utility: float = 0.0
    execution_time_seconds: float = 0.0
    sequence: list[RecoveryAction]
    timeline: list[RecoveryTimelinePoint]
    final_states: dict[str, HealthStatus]
    skipped_reasons: dict[str, str] = Field(default_factory=dict)
    invariants_verified: dict[str, bool] = Field(default_factory=dict)


class CompareStrategiesRequest(BaseModel):
    network_id: str = Field(..., min_length=1)
    simulation_id: str | None = None
    initial_failed_nodes: list[str] = Field(default_factory=list)
    initial_degraded_nodes: list[str] = Field(default_factory=list)
    budget: float = Field(default=80.0, ge=0.0)
    time_limit: float = Field(default=20.0, gt=0.0)
    available_teams: int = Field(default=2, ge=1, le=20)
    priority_weights: PriorityWeights = Field(default_factory=PriorityWeights)
    criterion: ComparisonCriterion = "availability"
    seed: int = 42
    save_experiment: bool = True
    experiment_title: str | None = None
    research_question: str | None = None
    notes: str = ""


class StrategyComparisonResponse(BaseModel):
    experiment_id: str | None = None
    network_id: str
    network_name: str
    simulation_id: str
    initial_failed_nodes: list[str]
    budget: float
    time_limit: float
    available_teams: int
    criterion: ComparisonCriterion
    winner_strategy: RecoveryStrategyName
    winner_reason: str
    impact_metrics: ImpactMetrics
    strategies: dict[RecoveryStrategyName, RecoveryResult]
    explanation: ExplanationOutput


class BackwardRecoveryComparisonRequest(BaseModel):
    network_id: str = Field(..., min_length=1)
    simulation_id: str | None = None
    initial_failed_nodes: list[str] = Field(default_factory=list)
    initial_degraded_nodes: list[str] = Field(default_factory=list)
    budget: float = Field(default=80.0, ge=0.0)
    time_limit: float = Field(default=20.0, gt=0.0)
    available_teams: int = Field(default=2, ge=1, le=20)
    priority_weights: PriorityWeights = Field(default_factory=PriorityWeights)
    stage_budgets: list[float] = Field(default_factory=list)
    seed: int = 42
    save_experiment: bool = True
    experiment_title: str | None = None
    notes: str = ""

    @field_validator("stage_budgets")
    @classmethod
    def validate_stage_budgets(cls, values: list[float]) -> list[float]:
        if any(not math.isfinite(value) or value < 0 for value in values):
            raise ValueError("Stage budgets must be non-negative.")
        if values and any(left > right for left, right in zip(values, values[1:])):
            raise ValueError("Stage budgets must be cumulative and non-decreasing.")
        return values

    @model_validator(mode="after")
    def validate_final_stage_budget(self):
        if self.stage_budgets and abs(self.stage_budgets[-1] - self.budget) > 1e-6:
            raise ValueError("The final cumulative stage budget must equal the total budget.")
        return self


class BackwardRecoveryComparisonResponse(BaseModel):
    experiment_id: str | None = None
    network_id: str
    network_name: str
    simulation_id: str
    initial_failed_nodes: list[str]
    budget: float
    stage_budgets: list[float]
    time_limit: float
    available_teams: int
    seed: int
    impact_metrics: ImpactMetrics
    strategies: dict[Literal["highest_impact", "backward_recovery"], RecoveryResult]
    explanation: ExplanationOutput


class ExperimentSummary(BaseModel):
    id: str
    title: str
    network_id: str
    network_name: str
    scenario_key: str | None
    research_question: str | None
    simulation_id: str | None
    initial_failures: list[str]
    budget: float
    time_limit: float
    available_teams: int
    winner_criterion: str
    winner_strategy: str
    impact_metrics: ImpactMetrics
    strategies: dict[str, Any]
    explanation: ExplanationOutput
    notes: str
    created_at: datetime


class ResearchSweepRequest(BaseModel):
    network_id: str = Field(..., min_length=1)
    research_question: Literal["RQ1", "RQ2", "RQ3", "RQ4"]
    initial_failed_nodes: list[str] = Field(default_factory=list)
    budgets: list[float] = Field(default_factory=lambda: [30.0, 60.0, 90.0, 130.0])
    time_limit: float = Field(default=24.0, gt=0.0)
    available_teams: int = Field(default=2, ge=1, le=20)
    seed: int = 42


class ResearchSweepResponse(BaseModel):
    research_question: str
    question_title: str
    network_id: str
    network_name: str
    runs: list[dict[str, Any]]
    baseline_summary: str
    methodology_summary: str
    limitations: list[str]
