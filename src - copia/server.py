"""
FastAPI Server for Edge Observer — Google Cloud Run compatible.

Exposes REST APIs for:
  - Telemetry ingestion & Closed-Loop orchestration (`POST /observe` or `POST /telemetry`)
  - Dynamic agent configuration & feature switches (`POST /config/agent`, `GET /config/agents`)
  - Health check (`GET /health`)
  - Prometheus metrics (`GET /metrics`)
  - Metrics snapshot (`GET /snapshot`)
"""

from __future__ import annotations
import os
import uvicorn
from typing import Dict, Any, Optional, List
from fastapi import FastAPI, Response, HTTPException, Body
from pydantic import BaseModel

from src.telemetry_schema import TelemetryEvent, FrictionObservation, ReconfigurationPlan
from src.closed_loop import ClosedLoopOrchestrator
from src.agent_config import default_registry, AgentConfig
from src.metrics import default_metrics
from src.l3_compressor import CompressedStateVector
from src.text_observe import AuditResult

app = FastAPI(
    title="Edge AI Observer Engine API",
    description="Low-latency closed-loop observation, control, and per-agent feature switching engine for Cloud Run.",
    version="1.0.0",
)

orchestrator = ClosedLoopOrchestrator(metrics=default_metrics, registry=default_registry)


class TelemetryResponse(BaseModel):
    observation: FrictionObservation
    compressed_vector: CompressedStateVector
    plan: ReconfigurationPlan
    audit: Optional[AuditResult] = None


@app.get("/health")
def health():
    return {"status": "ok", "service": "edge-observer"}


@app.get("/metrics")
def metrics():
    body = default_metrics.export_prometheus()
    return Response(content=body, media_type=default_metrics.content_type())


@app.get("/snapshot")
def snapshot():
    return default_metrics.snapshot()


@app.post("/observe", response_model=TelemetryResponse)
@app.post("/telemetry", response_model=TelemetryResponse)
def process_telemetry(event: TelemetryEvent):
    try:
        obs, comp, plan, audit = orchestrator.process_telemetry_event(event)
        return TelemetryResponse(
            observation=obs,
            compressed_vector=comp,
            plan=plan,
            audit=audit,
        )
    except Exception as e:
        raise HTTPException(status_code=500, detail=str(e))


@app.post("/config/agent", response_model=AgentConfig)
def set_agent_config(config: AgentConfig):
    default_registry.register_config(config)
    return config


@app.patch("/config/agent/{agent_id}", response_model=AgentConfig)
def update_agent_switches(
    agent_id: str,
    switches: Dict[str, Any] = Body(...),
    area: Optional[str] = None,
):
    updated = default_registry.update_agent_switches(agent_id, area=area, **switches)
    return updated


@app.get("/config/agents", response_model=Dict[str, AgentConfig])
def list_agent_configs():
    return default_registry.list_configs()


@app.get("/config/agent/{agent_id}", response_model=AgentConfig)
def get_agent_config(agent_id: str, area: Optional[str] = None):
    return default_registry.get_config(agent_id, area=area)


if __name__ == "__main__":
    port = int(os.environ.get("PORT", 8080))
    uvicorn.run(app, host="0.0.0.0", port=port)
