"""Minimal smoke tests for the telemetry schema."""

from src.telemetry_schema import TelemetryEvent, AgentRegime, ActionStrategy


def test_event_creation():
    e = TelemetryEvent(
        agent_id="a1",
        task_name="t1",
        status_mask=0x55555555,
        payload_hash=0x55555555,
    )
    assert e.schema_version == "1.0"
    assert e.status_mask == 0x55555555


def test_regime_enum():
    assert AgentRegime.ESTABLE.value == "ESTABLE"
    assert ActionStrategy.DIRECT_EXECUTION.value == "DIRECT_EXECUTION"
