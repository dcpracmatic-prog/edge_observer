"""
Metrics collection for Edge Observer.

- Primary backend: prometheus_client (if installed)
- Fallback: in-memory counters + structured JSON logging
Compatible with Prometheus, Grafana, VictoriaMetrics, Datadog agent, etc.
"""

from __future__ import annotations
import json
import logging
import time
from typing import Optional, Dict, Any
from contextlib import contextmanager

from src.telemetry_schema import (
    FrictionObservation,
    ReconfigurationPlan,
    ImpactMeasurement,
    AgentRegime,
    ActionStrategy,
)

logger = logging.getLogger("edge_observer.metrics")

# ---------------------------------------------------------------------------
# Optional Prometheus
# ---------------------------------------------------------------------------
_PROM = False
try:
    from prometheus_client import (
        Counter,
        Gauge,
        Histogram,
        CollectorRegistry,
        generate_latest,
        CONTENT_TYPE_LATEST,
    )
    _PROM = True
except ImportError:
    Counter = Gauge = Histogram = CollectorRegistry = None  # type: ignore
    generate_latest = CONTENT_TYPE_LATEST = None  # type: ignore


REGIME_TO_INT = {
    AgentRegime.ESTABLE: 0,
    AgentRegime.INESTABLE: 1,
    AgentRegime.CONFLICTO: 2,
}


class MetricsCollector:
    """
    Single entry-point for all observer metrics.
    Safe to call from the closed loop; never raises into the control path.
    """

    def __init__(self, namespace: str = "edge_observer", enable_prom: bool = True):
        self.namespace = namespace
        self._prom_enabled = bool(enable_prom and _PROM)
        self.registry = CollectorRegistry() if self._prom_enabled else None

        # In-memory fallback (always available)
        self._counters: Dict[str, float] = {}
        self._gauges: Dict[str, float] = {}
        self._last_obs: Optional[dict] = None

        if self._prom_enabled:
            self._init_prom()

    def _init_prom(self) -> None:
        ns = self.namespace
        self.friction = Histogram(
            f"{ns}_friction_score",
            "Raw friction score from SWAR kernel",
            buckets=(0.05, 0.1, 0.2, 0.3, 0.4, 0.5, 0.6, 0.75, 0.9, 1.0),
            registry=self.registry,
        )
        self.smoothed = Gauge(
            f"{ns}_smoothed_score",
            "Smoothed friction (AOM membrane)",
            registry=self.registry,
        )
        self.regime = Gauge(
            f"{ns}_regime",
            "Current regime (0=ESTABLE, 1=INESTABLE, 2=CONFLICTO)",
            registry=self.registry,
        )
        self.regime_transitions = Counter(
            f"{ns}_regime_transitions_total",
            "Number of regime transitions",
            registry=self.registry,
        )
        self.plans = Counter(
            f"{ns}_plans_total",
            "Reconfiguration plans applied",
            ["strategy"],
            registry=self.registry,
        )
        self.impact_success = Counter(
            f"{ns}_impact_success_total",
            "Successful impact measurements",
            registry=self.registry,
        )
        self.impact_failure = Counter(
            f"{ns}_impact_failure_total",
            "Failed impact measurements",
            registry=self.registry,
        )
        self.delta_friction = Histogram(
            f"{ns}_delta_friction",
            "Friction delta after actuation",
            buckets=(-0.5, -0.3, -0.1, 0.0, 0.1, 0.2, 0.4),
            registry=self.registry,
        )
        self.sensor_latency = Histogram(
            f"{ns}_sensor_latency_seconds",
            "Sensor observe latency",
            buckets=(0.0001, 0.0005, 0.001, 0.005, 0.01, 0.05),
            registry=self.registry,
        )
        self.factor_ruido = Gauge(
            f"{ns}_factor_ruido",
            "Hardware jitter noise factor from DSP calibrator",
            registry=self.registry,
        )
        self.hist_n = Gauge(
            f"{ns}_hist_n",
            "AOM membrane history window size",
            registry=self.registry,
        )
        self._last_regime: Optional[AgentRegime] = None

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------

    def set_dsp_config(self, factor_ruido: float, hist_n: int) -> None:
        self._gauges["factor_ruido"] = factor_ruido
        self._gauges["hist_n"] = float(hist_n)
        if self._prom_enabled:
            self.factor_ruido.set(factor_ruido)
            self.hist_n.set(hist_n)

    def record_observation(self, obs: FrictionObservation, latency_s: float = 0.0) -> None:
        try:
            self._gauges["friction"] = obs.friction_score
            self._gauges["smoothed"] = obs.smoothed_score
            self._gauges["regime"] = float(REGIME_TO_INT[obs.regime])
            self._last_obs = obs.model_dump(mode="json")

            if self._prom_enabled:
                self.friction.observe(obs.friction_score)
                self.smoothed.set(obs.smoothed_score)
                self.regime.set(REGIME_TO_INT[obs.regime])
                if latency_s > 0:
                    self.sensor_latency.observe(latency_s)

                if self._last_regime is not None and self._last_regime != obs.regime:
                    self.regime_transitions.inc()
                self._last_regime = obs.regime

            logger.info(
                json.dumps({
                    "event": "observation",
                    "event_id": obs.event_id,
                    "friction": obs.friction_score,
                    "smoothed": obs.smoothed_score,
                    "regime": obs.regime.value,
                    "latency_s": round(latency_s, 6),
                })
            )
        except Exception as e:
            logger.warning("metrics.record_observation failed: %s", e)

    def record_plan(self, plan: ReconfigurationPlan) -> None:
        try:
            key = f"plans_{plan.strategy.value}"
            self._counters[key] = self._counters.get(key, 0) + 1

            if self._prom_enabled:
                self.plans.labels(strategy=plan.strategy.value).inc()

            logger.info(
                json.dumps({
                    "event": "plan",
                    "event_id": plan.event_id,
                    "strategy": plan.strategy.value,
                    "confidence": plan.confidence,
                    "reason": plan.reason,
                })
            )
        except Exception as e:
            logger.warning("metrics.record_plan failed: %s", e)

    def record_impact(self, impact: ImpactMeasurement) -> None:
        try:
            if impact.success:
                self._counters["impact_success"] = self._counters.get("impact_success", 0) + 1
            else:
                self._counters["impact_failure"] = self._counters.get("impact_failure", 0) + 1

            if self._prom_enabled:
                if impact.success:
                    self.impact_success.inc()
                else:
                    self.impact_failure.inc()
                self.delta_friction.observe(impact.delta_friction)

            logger.info(
                json.dumps({
                    "event": "impact",
                    "event_id": impact.event_id,
                    "plan_id": impact.plan_id,
                    "delta_friction": impact.delta_friction,
                    "success": impact.success,
                    "before_regime": impact.before_regime.value,
                    "after_regime": impact.after_regime.value,
                })
            )
        except Exception as e:
            logger.warning("metrics.record_impact failed: %s", e)

    @contextmanager
    def measure_latency(self):
        t0 = time.perf_counter()
        try:
            yield
        finally:
            elapsed = time.perf_counter() - t0
            if self._prom_enabled:
                self.sensor_latency.observe(elapsed)

    def export_prometheus(self) -> bytes:
        if not self._prom_enabled or generate_latest is None:
            return b"# prometheus_client not installed\n"
        return generate_latest(self.registry)

    def content_type(self) -> str:
        return CONTENT_TYPE_LATEST if self._prom_enabled else "text/plain"

    def snapshot(self) -> Dict[str, Any]:
        """JSON-serializable snapshot for debugging or custom exporters."""
        return {
            "gauges": dict(self._gauges),
            "counters": dict(self._counters),
            "last_observation": self._last_obs,
            "prometheus_enabled": self._prom_enabled,
        }


# Global default collector (import and use, or inject your own)
default_metrics = MetricsCollector()
