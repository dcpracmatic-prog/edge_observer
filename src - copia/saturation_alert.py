"""
Saturation / outbreak alert rule for Edge Observer.

Detects application-level saturation patterns that often accompany
agent-layer DoS or cascading failure:

  - Many agents entering CONFLICTO in a short window
  - High fraction of observations in CONFLICTO
  - Elevated event rate

Deterministic, no ML. Emits a boolean alert + metrics.
"""

from __future__ import annotations
import time
from collections import deque
from dataclasses import dataclass, field
from typing import Deque, Dict, Optional, Set

from src.telemetry_schema import FrictionObservation, AgentRegime, TelemetryEvent
from src.metrics import MetricsCollector, default_metrics


@dataclass
class SaturationConfig:
    """Tunable thresholds for the saturation rule."""
    window_seconds: float = 30.0          # sliding window
    min_agents_in_conflicto: int = 3      # distinct agents in CONFLICTO
    min_conflicto_fraction: float = 0.40  # fraction of obs in CONFLICTO
    min_events_in_window: int = 10        # avoid firing on tiny samples
    max_events_per_second: float = 50.0   # rate spike threshold
    high_friction_threshold: float = 0.60 # alternative signal


@dataclass
class _ObsRecord:
    ts: float
    agent_id: str
    regime: AgentRegime
    friction: float


@dataclass
class SaturationState:
    is_alert: bool = False
    reason: str = ""
    agents_in_conflicto: int = 0
    conflicto_fraction: float = 0.0
    events_per_second: float = 0.0
    events_in_window: int = 0
    checked_at: float = 0.0


class SaturationDetector:
    """
    Sliding-window detector. Call `update()` on every observation.
    Then read `state` or `is_alerting`.
    """

    def __init__(
        self,
        config: Optional[SaturationConfig] = None,
        metrics: Optional[MetricsCollector] = None,
    ):
        self.config = config or SaturationConfig()
        self.metrics = metrics or default_metrics
        self._window: Deque[_ObsRecord] = deque()
        self.state = SaturationState()
        self._agent_ids: Dict[str, float] = {}  # last seen

        # Prometheus gauges (best-effort; safe if prom not available)
        self._init_metrics()

    def _init_metrics(self) -> None:
        if not getattr(self.metrics, "_prom_enabled", False):
            return
        try:
            from prometheus_client import Gauge, Counter
            ns = self.metrics.namespace
            reg = self.metrics.registry
            self._gauge_alert = Gauge(
                f"{ns}_saturation_alert",
                "1 if saturation alert is active, else 0",
                registry=reg,
            )
            self._gauge_conflicto_frac = Gauge(
                f"{ns}_conflicto_fraction",
                "Fraction of observations in CONFLICTO in the window",
                registry=reg,
            )
            self._gauge_agents_conflicto = Gauge(
                f"{ns}_agents_in_conflicto",
                "Distinct agents currently in CONFLICTO in the window",
                registry=reg,
            )
            self._gauge_eps = Gauge(
                f"{ns}_events_per_second",
                "Observation rate in the sliding window",
                registry=reg,
            )
            self._counter_alerts = Counter(
                f"{ns}_saturation_alerts_total",
                "Times the saturation alert was raised",
                registry=reg,
            )
            self._last_alert_active = False
        except Exception:
            self._gauge_alert = None

    def _prune(self, now: float) -> None:
        cutoff = now - self.config.window_seconds
        while self._window and self._window[0].ts < cutoff:
            self._window.popleft()

    def update(
        self,
        obs: FrictionObservation,
        event: Optional[TelemetryEvent] = None,
        agent_id: Optional[str] = None,
    ) -> SaturationState:
        now = time.time()
        aid = agent_id or (event.agent_id if event else obs.event_id)

        self._window.append(
            _ObsRecord(
                ts=now,
                agent_id=aid,
                regime=obs.regime,
                friction=obs.friction_score,
            )
        )
        self._prune(now)

        n = len(self._window)
        if n == 0:
            self.state = SaturationState(checked_at=now)
            self._publish_metrics()
            return self.state

        # Distinct agents in CONFLICTO or high friction
        agents_conflicto: Set[str] = set()
        n_conflicto = 0
        for rec in self._window:
            if rec.regime == AgentRegime.CONFLICTO or rec.friction >= self.config.high_friction_threshold:
                agents_conflicto.add(rec.agent_id)
                if rec.regime == AgentRegime.CONFLICTO:
                    n_conflicto += 1

        conflicto_fraction = n_conflicto / n
        span = max(self._window[-1].ts - self._window[0].ts, 1e-6)
        eps = n / span if n > 1 else (1.0 / self.config.window_seconds)

        reasons = []
        alert = False

        if n >= self.config.min_events_in_window:
            if len(agents_conflicto) >= self.config.min_agents_in_conflicto:
                alert = True
                reasons.append(
                    f"{len(agents_conflicto)} agents in CONFLICTO/high-friction "
                    f"(threshold {self.config.min_agents_in_conflicto})"
                )
            if conflicto_fraction >= self.config.min_conflicto_fraction:
                alert = True
                reasons.append(
                    f"CONFLICTO fraction {conflicto_fraction:.2f} "
                    f">= {self.config.min_conflicto_fraction}"
                )
            if eps >= self.config.max_events_per_second:
                alert = True
                reasons.append(
                    f"event rate {eps:.1f}/s >= {self.config.max_events_per_second}/s"
                )

        self.state = SaturationState(
            is_alert=alert,
            reason="; ".join(reasons) if reasons else "",
            agents_in_conflicto=len(agents_conflicto),
            conflicto_fraction=round(conflicto_fraction, 4),
            events_per_second=round(eps, 2),
            events_in_window=n,
            checked_at=now,
        )
        self._publish_metrics()
        return self.state

    def _publish_metrics(self) -> None:
        s = self.state
        if not getattr(self.metrics, "_prom_enabled", False):
            return
        try:
            if self._gauge_alert is not None:
                self._gauge_alert.set(1.0 if s.is_alert else 0.0)
                self._gauge_conflicto_frac.set(s.conflicto_fraction)
                self._gauge_agents_conflicto.set(s.agents_in_conflicto)
                self._gauge_eps.set(s.events_per_second)
                if s.is_alert and not self._last_alert_active:
                    self._counter_alerts.inc()
                self._last_alert_active = s.is_alert
        except Exception:
            pass

    @property
    def is_alerting(self) -> bool:
        return self.state.is_alert
