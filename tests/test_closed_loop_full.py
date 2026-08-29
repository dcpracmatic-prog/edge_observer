"""Integration tests for the full 6-phase closed-loop architecture."""

import pytest
from src.closed_loop import ClosedLoopOrchestrator
from validation.friction_dataset import generate_healthy_event, generate_degraded_event


def test_full_closed_loop_execution():
    orchestrator = ClosedLoopOrchestrator()

    # Process healthy event
    h_evt = generate_healthy_event("test_agent")
    obs, comp, plan, audit = orchestrator.process_telemetry_event(h_evt)

    assert obs.event_id == h_evt.event_id
    assert comp.original_size_bytes > comp.compressed_size_bytes
    assert plan.strategy is not None

    # Process degraded event with logs
    d_evt = generate_degraded_event("test_agent_degraded")
    obs_d, comp_d, plan_d, audit_d = orchestrator.process_telemetry_event(d_evt)

    assert obs_d.event_id == d_evt.event_id
    assert audit_d is not None
