"""Unit tests for individual components of Edge Observer."""

import pytest
from src.telemetry_schema import TelemetryEvent, FrictionObservation, AgentRegime, ActionStrategy
from src.primitive_observer import BareMetalEngine, DynamicAOMMembrane
from src.dsp_profiler import extraer_firma, calibrar_dsp
from src.l3_compressor import L3Compressor
from src.llm_controller import AgenticLLMController
from src.text_observe import TextObserveGuardrail


def test_swar_bare_metal_engine():
    engine = BareMetalEngine()
    # High similarity -> low friction score
    f_low = engine.evaluate_friction(0x5555555555555555, 0x5555555555555555)
    assert f_low == 0.0

    # High dissimilarity -> high friction score
    f_high = engine.evaluate_friction(0x5555555555555555, 0xAAAAAAAAAAAAAAAA)
    assert f_high > 0.0

    # Text noise evaluation
    noise_clean = engine.evaluate_text_noise('{"status": "ok"}')
    assert 0.0 <= noise_clean <= 1.0


def test_dsp_profiler():
    cfg = calibrar_dsp()
    assert "firma" in cfg
    assert "factor_ruido" in cfg
    assert 12 <= cfg["hist_n"] <= 60


def test_aom_membrane_hysteresis():
    membrane = DynamicAOMMembrane(capacity=10)
    # Starts ESTABLE
    state, s1 = membrane.push(0.1)
    assert state == "ESTABLE"

    # Push high values to transition to INESTABLE / CONFLICTO
    for _ in range(15):
        state, _ = membrane.push(0.85)

    assert state in ("INESTABLE", "CONFLICTO")


def test_l3_compressor():
    compressor = L3Compressor()
    evt = TelemetryEvent(
        agent_id="ag1",
        task_name="t1",
        status_mask=0x12345678,
        payload_hash=0x87654321,
        raw_logs="Log output sample " * 20,
    )
    obs = FrictionObservation(
        event_id=evt.event_id,
        friction_score=0.25,
        smoothed_score=0.20,
        regime=AgentRegime.ESTABLE,
        jitter_factor=0.23,
        hist_n_used=12,
    )
    comp = compressor.project_event(evt, obs)
    assert comp.compression_ratio > 0.0
    assert len(comp.vector) == 8


def test_llm_controller_reconfiguration():
    controller = AgenticLLMController()
    evt = TelemetryEvent(agent_id="ag1", task_name="t1", status_mask=0, payload_hash=0, error_count=5, latency_ms=800.0)
    obs = FrictionObservation(
        event_id=evt.event_id,
        friction_score=0.8,
        smoothed_score=0.75,
        regime=AgentRegime.CONFLICTO,
        jitter_factor=0.85,
        hist_n_used=12,
    )
    plan = controller.decide(obs, evt)
    assert plan.strategy in (ActionStrategy.MIGRAR_A_BATCH, ActionStrategy.REDUCIR_CONCURRENCIA, ActionStrategy.BLOQUEAR)


def test_text_observe_guardrail():
    auditor = TextObserveGuardrail(max_noise_threshold=0.65)
    res_valid = auditor.audit_output('{"valid": true}', expected_format="json")
    assert res_valid.is_valid is True

    res_invalid = auditor.audit_output('not json text', expected_format="json")
    assert res_invalid.is_valid is False
