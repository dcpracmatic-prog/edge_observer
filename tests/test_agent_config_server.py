"""
Unit and integration tests for Agent Configurations and Cloud Run FastAPI Server.
"""

import pytest
from fastapi.testclient import TestClient
from src.server import app
from src.agent_config import AgentConfigRegistry, AgentConfig
from src.telemetry_schema import TelemetryEvent, ActionStrategy, AgentRegime
from src.closed_loop import ClosedLoopOrchestrator


client = TestClient(app)


def test_health_endpoint():
    response = client.get("/health")
    assert response.status_code == 200
    assert response.json() == {"status": "ok", "service": "edge-observer"}


def test_agent_config_registration_and_switching():
    registry = AgentConfigRegistry()
    
    # Register custom agent config
    cfg = AgentConfig(
        agent_id="sales_agent_01",
        area="sales",
        enable_text_observe_guardrail=False,
        max_noise_threshold=0.30,
        allowed_strategies={ActionStrategy.DIRECT_EXECUTION, ActionStrategy.REDUCIR_CONCURRENCIA},
    )
    registry.register_config(cfg)
    
    fetched = registry.get_config("sales_agent_01")
    assert fetched.area == "sales"
    assert fetched.enable_text_observe_guardrail is False
    assert fetched.max_noise_threshold == 0.30

    # Test closed loop behavior with agent switches
    orchestrator = ClosedLoopOrchestrator(registry=registry)
    evt = TelemetryEvent(
        agent_id="sales_agent_01",
        task_name="lead_qualification",
        status_mask=0xFF00FF00FF00FF00,
        payload_hash=0x123456789ABCDEF0,
        raw_logs="High noise log output !#$%^&*",
    )

    obs, comp, plan, audit = orchestrator.process_telemetry_event(evt)
    # text guardrail is disabled for this agent
    assert audit is None


def test_agent_disabled_switch():
    registry = AgentConfigRegistry()
    cfg = AgentConfig(agent_id="support_agent", enabled=False)
    registry.register_config(cfg)

    orchestrator = ClosedLoopOrchestrator(registry=registry)
    evt = TelemetryEvent(
        agent_id="support_agent",
        task_name="ticket_response",
        status_mask=0xFF00,
        payload_hash=0x5555,
    )

    obs, comp, plan, audit = orchestrator.process_telemetry_event(evt)
    assert plan.strategy == ActionStrategy.BLOQUEAR
    assert "disabled" in plan.reason


def test_api_observe_and_config_endpoints():
    # 1. Update config via API
    config_payload = {
        "agent_id": "api_agent",
        "area": "finance",
        "enable_swar_friction": True,
        "enable_text_observe_guardrail": True,
        "max_noise_threshold": 0.80,
    }
    resp = client.post("/config/agent", json=config_payload)
    assert resp.status_code == 200
    assert resp.json()["area"] == "finance"

    # 2. Post telemetry
    telemetry_payload = {
        "agent_id": "api_agent",
        "task_name": "transaction_audit",
        "status_mask": 255,
        "payload_hash": 65535,
        "raw_logs": "Normal clean transaction log payload.",
    }
    resp = client.post("/observe", json=telemetry_payload)
    assert resp.status_code == 200
    data = resp.json()
    assert "observation" in data
    assert "compressed_vector" in data
    assert "plan" in data
    assert data["observation"]["event_id"] is not None

    # 3. Patch config via API
    resp = client.patch("/config/agent/api_agent", json={"enable_l3_compression": False})
    assert resp.status_code == 200
    assert resp.json()["enable_l3_compression"] is False
