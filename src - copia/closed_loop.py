"""
Complete 6-Phase Closed-Loop Architecture for Edge AI Observer & Optimization Engine:

1. Hardware DSP Profiling (tau extraction & signature calibration)
2. Bare-Metal SWAR Ingestion & Bitwise Evaluation
3. Dynamic AOM Membrane (Schmitt Hysteresis anti-chatter state engine)
4. L_3 Vector State Compression (up to 90% prompt token density optimization)
5. Reasoning Agent LLM Controller (Self-healing fleet reconfiguration under INESTABLE / CONFLICTO)
6. Post-Generation Audit Guardrail (text_observe verification)
"""

from __future__ import annotations
import time
import uuid
import logging
from typing import Dict, Any, Optional, Tuple

from src.telemetry_schema import (
    TelemetryEvent,
    FrictionObservation,
    ReconfigurationPlan,
    ImpactMeasurement,
    AgentRegime,
    ActionStrategy,
)
from src.primitive_observer import BareMetalEngine, DynamicAOMMembrane
from src.dsp_profiler import calibrar_dsp
from src.l3_compressor import L3Compressor, CompressedStateVector
from src.llm_controller import AgenticLLMController
from src.text_observe import TextObserveGuardrail, AuditResult
from src.control_loop import Sensor, Controller, Actuator, Measurer
from src.metrics import MetricsCollector, default_metrics
from src.saturation_alert import SaturationDetector, SaturationConfig
from src.agent_performance import AgentPerformanceTracker
from src.agent_config import AgentConfigRegistry, default_registry, AgentConfig
from validation.friction_dataset import generate_healthy_event, generate_degraded_event

logging.basicConfig(level=logging.INFO, format="%(message)s")


class SWARSensor(Sensor):
    """Fases 1, 2, 3: Profiling DSP, Ingesta SWAR y Membrana AOM."""

    def __init__(self, metrics: MetricsCollector | None = None):
        self.engine = BareMetalEngine()
        cfg = calibrar_dsp()
        self.membrane = DynamicAOMMembrane(capacity=cfg["hist_n"])
        self.hist_n = cfg["hist_n"]
        self.dsp_config = cfg
        self.metrics = metrics or default_metrics
        self.metrics.set_dsp_config(cfg["factor_ruido"], cfg["hist_n"])
        print(f"[FASE 1 - DSP] regime={cfg['regime']} hist_n={cfg['hist_n']} factor_ruido={cfg['factor_ruido']}")

    def observe(self, event: TelemetryEvent) -> FrictionObservation:
        t0 = time.perf_counter()
        # Fase 2: SWAR Bare-metal
        friction = self.engine.evaluate_friction(event.status_mask, event.payload_hash)
        # Fase 3: Dynamic AOM Membrane
        regime_str, smoothed = self.membrane.push(friction)
        latency = time.perf_counter() - t0

        obs = FrictionObservation(
            event_id=event.event_id,
            friction_score=round(friction, 4),
            smoothed_score=round(smoothed, 4),
            regime=AgentRegime(regime_str),
            jitter_factor=round(smoothed * 1.15, 4),
            hist_n_used=self.hist_n,
        )
        self.metrics.record_observation(obs, latency_s=latency)
        return obs


class ClosedLoopOrchestrator:
    """
    Orquestador completo del Ciclo Cerrado de 6 Fases.
    Adaptable con switches de funciones por agente y área.
    """

    def __init__(
        self,
        metrics: MetricsCollector | None = None,
        registry: AgentConfigRegistry | None = None,
    ):
        self.metrics = metrics or default_metrics
        self.registry = registry or default_registry
        self.sensor = SWARSensor(metrics=self.metrics)
        self.compressor = L3Compressor()
        self.controller = AgenticLLMController()
        self.auditor = TextObserveGuardrail()

        self.saturation_detector = SaturationDetector(
            config=SaturationConfig(min_agents_in_conflicto=2, window_seconds=10.0),
            metrics=self.metrics,
        )
        self.performance_tracker = AgentPerformanceTracker(metrics=self.metrics)

    def process_telemetry_event(
        self,
        event: TelemetryEvent,
        agent_config: Optional[AgentConfig] = None,
    ) -> Tuple[FrictionObservation, CompressedStateVector, ReconfigurationPlan, Optional[AuditResult]]:
        area = event.extra.get("area") if isinstance(event.extra, dict) else None
        cfg = agent_config or self.registry.get_config(event.agent_id, area=area)

        # Check if agent execution is disabled
        if not cfg.enabled:
            obs = FrictionObservation(
                event_id=event.event_id,
                friction_score=0.0,
                smoothed_score=0.0,
                regime=AgentRegime.ESTABLE,
                jitter_factor=0.0,
                hist_n_used=self.sensor.hist_n,
            )
            comp = self.compressor.project_event(event, obs)
            plan = ReconfigurationPlan(
                event_id=event.event_id,
                strategy=ActionStrategy.BLOQUEAR,
                parameters={"disabled": True},
                reason=f"Agent '{event.agent_id}' disabled by configuration.",
                confidence=1.0,
            )
            return obs, comp, plan, None

        # Fase 1, 2, 3: Observation (SWAR bitwise friction)
        if cfg.enable_swar_friction:
            obs = self.sensor.observe(event)
        else:
            obs = FrictionObservation(
                event_id=event.event_id,
                friction_score=0.0,
                smoothed_score=0.0,
                regime=AgentRegime.ESTABLE,
                jitter_factor=0.0,
                hist_n_used=self.sensor.hist_n,
            )

        # Track saturation & fleet performance
        if cfg.enable_saturation_alert:
            self.saturation_detector.update(obs=obs, event=event)

        # Fase 4: Vector State Compression (L_3)
        if cfg.enable_l3_compression:
            compressed = self.compressor.project_event(event, obs)
        else:
            compressed = CompressedStateVector(
                agent_id=event.agent_id,
                task_name=event.task_name,
                regime=obs.regime.value,
                friction_score=obs.friction_score,
                smoothed_score=obs.smoothed_score,
                error_count=event.error_count,
                vector=[0.0] * 8,
                original_size_bytes=len(event.model_dump_json().encode("utf-8")),
                compressed_size_bytes=len(event.model_dump_json().encode("utf-8")),
                compression_ratio=0.0,
                prompt_payload=event.model_dump_json(),
            )

        # Fase 5: Agentic Reasoning Controller
        if cfg.enable_llm_controller:
            plan = self.controller.decide(obs, event)
            # Filter plan strategy if not in agent's allowed strategies
            if plan.strategy not in cfg.allowed_strategies:
                plan = ReconfigurationPlan(
                    event_id=event.event_id,
                    strategy=ActionStrategy.DIRECT_EXECUTION,
                    parameters=plan.parameters,
                    reason=f"{plan.reason} [Strategy {plan.strategy.value} overridden; not in agent allowed_strategies]",
                    confidence=plan.confidence,
                )
        else:
            plan = ReconfigurationPlan(
                event_id=event.event_id,
                strategy=ActionStrategy.DIRECT_EXECUTION,
                parameters={},
                reason="LLM Controller disabled for agent.",
                confidence=1.0,
            )

        # Record agent metrics
        self.performance_tracker.record_event(event, obs)
        self.performance_tracker.record_plan(event.agent_id, plan)

        # Fase 6: Auditoría posterior text_observe
        audit_res: Optional[AuditResult] = None
        if cfg.enable_text_observe_guardrail and event.raw_logs:
            audit_res = self.auditor.audit_output(
                event.raw_logs,
                max_noise_threshold=cfg.max_noise_threshold,
            )

        return obs, compressed, plan, audit_res


def demo_full_6_phase_pipeline():
    print("=" * 60)
    print("Edge AI Observer & Optimization Engine — Full 6-Phase Demo")
    print("=" * 60)

    orchestrator = ClosedLoopOrchestrator()

    # 1. Healthy Event
    h_evt = generate_healthy_event("agent_alpha")
    obs, comp, plan, audit = orchestrator.process_telemetry_event(h_evt)

    print("\n--- HEALTHY AGENT TELEMETRY ---")
    print(f"[FASE 2/3 OBS] regime={obs.regime.value} friction={obs.friction_score} smoothed={obs.smoothed_score}")
    print(f"[FASE 4 L_3] orig={comp.original_size_bytes}B comp={comp.compressed_size_bytes}B ratio={comp.compression_ratio}%")
    print(f"[FASE 5 LLM] strategy={plan.strategy.value} reason={plan.reason}")

    # 2. Degraded Burst Events
    print("\n--- DEGRADED AGENT BURST TELEMETRY ---")
    for i in range(5):
        d_evt = generate_degraded_event(f"degraded_agent_{i%2}")
        obs, comp, plan, audit = orchestrator.process_telemetry_event(d_evt)
        print(f"[{i+1}/5 OBS] agent={d_evt.agent_id} regime={obs.regime.value} friction={obs.friction_score}")
        print(f"     [L_3] ratio={comp.compression_ratio}% | [LLM] strategy={plan.strategy.value}")
        if audit:
            print(f"     [FASE 6 text_observe] valid={audit.is_valid} noise={audit.noise_score} summary={audit.audit_summary}")

    # Check Saturation Alert
    sat_state = orchestrator.saturation_detector.state
    print("\n--- SATURATION SYSTEM STATE ---")
    print(f"  Alert Active    : {sat_state.is_alert}")
    print(f"  Active Reason   : {sat_state.reason}")
    print(f"  Conflict Agents : {sat_state.agents_in_conflicto}")
    print(f"  Event Throughput: {round(sat_state.events_per_second, 2)} evt/s")

    # Fleet performance summary
    fleet_snap = orchestrator.performance_tracker.fleet_snapshot()
    print("\n--- FLEET PERFORMANCE SUMMARY ---")
    print(f"  Active Agents : {fleet_snap['active_agents']}")
    print(f"  Total Events  : {fleet_snap['total_events']}")


if __name__ == "__main__":
    demo_full_6_phase_pipeline()
