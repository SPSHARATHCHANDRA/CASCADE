"""SQLAlchemy ORM models for networks, simulations, and experiments."""

from datetime import datetime, timezone
from sqlalchemy import Boolean, Column, DateTime, Float, Integer, String, Text

from .database import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc)


class NetworkRecord(Base):
    __tablename__ = "networks"

    id = Column(String(64), primary_key=True, index=True)
    name = Column(String(200), nullable=False)
    description = Column(Text, default="", nullable=False)
    scenario_key = Column(String(64), nullable=True, index=True)
    is_scenario = Column(Boolean, default=False, nullable=False)
    nodes_json = Column(Text, nullable=False)
    edges_json = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
    updated_at = Column(DateTime(timezone=True), default=utcnow, onupdate=utcnow, nullable=False)


class SimulationRecord(Base):
    __tablename__ = "simulations"

    id = Column(String(64), primary_key=True, index=True)
    network_id = Column(String(64), nullable=False, index=True)
    network_name = Column(String(200), nullable=False)
    initial_failures_json = Column(Text, nullable=False)
    initial_degraded_json = Column(Text, default="[]", nullable=False)
    config_json = Column(Text, nullable=False)
    steps_json = Column(Text, nullable=False)
    event_log_json = Column(Text, nullable=False)
    final_states_json = Column(Text, nullable=False)
    impact_metrics_json = Column(Text, nullable=False)
    explanation_json = Column(Text, nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)


class ExperimentRecord(Base):
    __tablename__ = "experiments"

    id = Column(String(64), primary_key=True, index=True)
    title = Column(String(250), nullable=False)
    network_id = Column(String(64), nullable=False, index=True)
    network_name = Column(String(200), nullable=False)
    scenario_key = Column(String(64), nullable=True)
    research_question = Column(String(64), nullable=True)
    simulation_id = Column(String(64), nullable=True)
    initial_failures_json = Column(Text, nullable=False)
    budget = Column(Float, nullable=False)
    time_limit = Column(Float, nullable=False)
    available_teams = Column(Integer, nullable=False)
    priority_weights_json = Column(Text, nullable=False)
    strategies_json = Column(Text, nullable=False)
    winner_criterion = Column(String(64), nullable=False)
    winner_strategy = Column(String(64), nullable=False)
    impact_metrics_json = Column(Text, nullable=False)
    explanation_json = Column(Text, nullable=False)
    notes = Column(Text, default="", nullable=False)
    created_at = Column(DateTime(timezone=True), default=utcnow, nullable=False)
