"""
Agent performance metrics for Edge Observer.

Tracks per-agent and fleet-level operational health:
  - latency, error rate, friction trend
  - time spent in each regime
  - success / reconfiguration rates
  - throughput (events processed)

Emits Prometheus series when available, plus a JSON snapshot API.
"""

from __future__ import annotations
import time
from collections import defaultdict
from dataclasses import dataclass, field
from typing import Dict, Optional, List, Any

from src.telemetry_schema import (
    TelemetryEvent,
    FrictionObservation,
    ReconfigurationPlan,
    ImpactMeasurement,
    AgentRegime,
    ActionStrategy,
)
from src.metrics import MetricsCollector, default_metrics


@dataclass
class AgentStats:
    agent_id: str
    events: int = 0
    errors: int = 0
    latency_sum_ms: float = 0.0
    friction_sum: float = 0.0
    regime_counts: Dict[str, int] = field(default_factory=lambda: {
        "ESTABLE": 0, "INESTABLE": 0, "CONFLICTO": 0
    })
    direct_executions: int = 0
    reconfigurations: int = 0
    impact_success: int = 0
    impact_failure: int = 0
    last_friction: float = 0.0
    last_regime: str = "ESTABLE"
    last_seen: float = 0.0

    @property
    def avg_latency_ms(self) -> float:
        return self.latency_sum_ms / self.events if self.events else 0.0

    @property
    def avg_friction(self) -> float:
        return self.friction_sum / self.events if self.events else 0.0

    @property
    def error_rate(self) -> float:
        return self.errors / self.events if self.events else 0.0

    @property
    def success_rate(self) -> float:
        total = self.direct_executions + self.reconfigurations
        if total == 0:
            return 1.0
        # Direct = success path; impact_success counts recovered reconfigs
        return (self.direct_executions + self.impact_success) / total

    def to_dict(self) -> Dict[str, Any]:
        return {
            "agent_id": self.agent_id,
            "events": self.events,
            "avg_latency_ms": round(self.avg_latency_ms, 2),
            "avg_friction": round(self.avg_friction, 4),
            "error_rate": round(self.error_rate, 4),
            "success_rate": round(self.success_rate, 4),
            "regime_counts": dict(self.regime_counts),
            "direct_executions": self.direct_executions,
            "reconfigurations": self.reconfigurations,
            "impact_success": self.impact_success,
            "impact_failure": self.impact_failure,
            "last_friction": self.last_friction,
            "last_regime": self.last_regime,
            "last_seen": self.last_seen,
        }


class AgentPerformanceTracker:
    """
    Accumulates per-agent and fleet performance metrics.
    Call record_* methods from the closed loop.
    """

    def __init__(self, metrics: Optional[MetricsCollector] = None):
        self.metrics = metrics or default_metrics
        self._agents: Dict[str, AgentStats] = {}
        self._fleet_events = 0
        self._fleet_start = time.time()
        self._init_prom()

    def _init_prom(self) -> None:
        self._prom = False
        if not getattr(self.metrics, "_prom_enabled", False):
            return
        try:
            from prometheus_client import Counter, Gauge, Histogram
            ns = self.metrics.namespace
            reg = self.metrics.registry

            self.prom_events = Counter(
                f"{ns}_agent_events_total",
                "Telemetry events processed per agent",
                ["agent_id"],
                registry=reg,
            )
            self.prom_errors = Counter(
                f"{ns}_agent_errors_total",
                "Error-bearing events per agent",
                ["agent_id"],
                registry=reg,
            )
            self.prom_latency = Histogram(
                f"{ns}_agent_latency_ms",
                "Reported agent latency in milliseconds",
                ["agent_id"],
                buckets=(5, 10, 25, 50, 100, 250, 500, 1000, 2000, 5000),
                registry=reg,
            )
            self.prom_friction = Gauge(
                f"{ns}_agent_friction",
                "Last friction score per agent",
                ["agent_id"],
                registry=reg,
            )
            self.prom_regime = Gauge(
                f"{ns}_agent_regime",
                "Last regime per agent (0=ESTABLE,1=INESTABLE,2=CONFLICTO)",
                ["agent_id"],
                registry=reg,
            )
            self.prom_success_rate = Gauge(
                f"{ns}_agent_success_rate",
                "Running success rate per agent",
                ["agent_id"],
                registry=reg,
            )
            self.prom_fleet_throughput = Gauge(
                f"{ns}_fleet_events_per_second",
                "Fleet-wide event throughput since start",
                registry=reg,
            )
            self.prom_fleet_agents = Gauge(
                f"{ns}_fleet_active_agents",
                "Number of agents seen",
                registry=reg,
            )
            self._prom = True
            self._regime_map = {"ESTABLE": 0, "INESTABLE": 1, "CONFLICTO": 2}
        except Exception:
            self._prom = False

    def _get(self, agent_id: str) -> AgentStats:
        if agent_id not in self._agents:
            self._agents[agent_id] = AgentStats(agent_id=agent_id)
        return self._agents[agent_id]

    def record_event(self, event: TelemetryEvent, obs: FrictionObservation) -> None:
        s = self._get(event.agent_id)
        s.events += 1
        s.friction_sum += obs.friction_score
        s.last_friction = obs.friction_score
        s.last_regime = obs.regime.value
        s.regime_counts[obs.regime.value] = s.regime_counts.get(obs.regime.value, 0) + 1
        s.last_seen = time.time()
        self._fleet_events += 1

        if event.latency_ms is not None:
            s.latency_sum_ms += event.latency_ms
        if event.error_count > 0:
            s.errors += event.error_count

        if self._prom:
            try:
                self.prom_events.labels(agent_id=event.agent_id).inc()
                if event.error_count > 0:
                    self.prom_errors.labels(agent_id=event.agent_id).inc(event.error_count)
                if event.latency_ms is not None:
                    self.prom_latency.labels(agent_id=event.agent_id).observe(event.latency_ms)
                self.prom_friction.labels(agent_id=event.agent_id).set(obs.friction_score)
                self.prom_regime.labels(agent_id=event.agent_id).set(
                    self._regime_map.get(obs.regime.value, 0)
                )
                self.prom_success_rate.labels(agent_id=event.agent_id).set(s.success_rate)
                elapsed = max(time.time() - self._fleet_start, 1e-6)
                self.prom_fleet_throughput.set(self._fleet_events / elapsed)
                self.prom_fleet_agents.set(len(self._agents))
            except Exception:
                pass

    def record_plan(self, agent_id: str, plan: ReconfigurationPlan) -> None:
        s = self._get(agent_id)
        if plan.strategy == ActionStrategy.DIRECT_EXECUTION:
            s.direct_executions += 1
        else:
            s.reconfigurations += 1
        if self._prom:
            try:
                self.prom_success_rate.labels(agent_id=agent_id).set(s.success_rate)
            except Exception:
                pass

    def record_impact(self, agent_id: str, impact: ImpactMeasurement) -> None:
        s = self._get(agent_id)
        if impact.success:
            s.impact_success += 1
        else:
            s.impact_failure += 1
        if self._prom:
            try:
                self.prom_success_rate.labels(agent_id=agent_id).set(s.success_rate)
            except Exception:
                pass

    def agent_snapshot(self, agent_id: str) -> Optional[Dict[str, Any]]:
        s = self._agents.get(agent_id)
        return s.to_dict() if s else None

    def fleet_snapshot(self) -> Dict[str, Any]:
        elapsed = max(time.time() - self._fleet_start, 1e-6)
        agents = [s.to_dict() for s in self._agents.values()]
        return {
            "active_agents": len(self._agents),
            "total_events": self._fleet_events,
            "throughput_eps": round(self._fleet_events / elapsed, 2),
            "uptime_seconds": round(elapsed, 1),
            "agents": agents,
        }

    def top_by_friction(self, n: int = 5) -> List[Dict[str, Any]]:
        ranked = sorted(
            self._agents.values(),
            key=lambda s: s.avg_friction,
            reverse=True,
        )
        return [s.to_dict() for s in ranked[:n]]

    def top_by_error_rate(self, n: int = 5) -> List[Dict[str, Any]]:
        ranked = sorted(
            self._agents.values(),
            key=lambda s: s.error_rate,
            reverse=True,
        )
        return [s.to_dict() for s in ranked[:n]]
