"""Cloud Run-ready HTTP API for Edge Observer MVP.

Endpoints:
  GET  /health   liveness/readiness check
  POST /observe  observe one telemetry event and return observation, compression,
                 deterministic/LLM decision, and optional text audit
  GET  /metrics  Prometheus-compatible metrics
  GET  /snapshot JSON metrics snapshot
"""
from __future__ import annotations

import json
import os
import sys
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from typing import Any

# Allow execution with: python api/server.py
ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from pydantic import ValidationError
from src.closed_loop import ClosedLoopOrchestrator
from src.metrics import default_metrics
from src.telemetry_schema import TelemetryEvent


class ObserverService:
    def __init__(self) -> None:
        self.started_at = time.time()
        self.orchestrator = ClosedLoopOrchestrator(metrics=default_metrics)

    def process(self, payload: dict[str, Any]) -> dict[str, Any]:
        event_data = payload.get("event", payload)
        event = TelemetryEvent.model_validate(event_data)
        obs, comp, plan, _raw_audit = self.orchestrator.process_telemetry_event(event)
        plan_json = json.dumps(plan.model_dump(mode="json"), separators=(",", ":"))
        audit = self.orchestrator.auditor.audit_output(plan_json, expected_format="json")

        return {
            "schema_version": event.schema_version,
            "event_id": event.event_id,
            "observer": {
                "friction_score": obs.friction_score,
                "smoothed_score": obs.smoothed_score,
                "regime": obs.regime.value,
                "jitter_factor": obs.jitter_factor,
                "hist_n_used": obs.hist_n_used,
            },
            "compression": {
                "original_size_bytes": comp.original_size_bytes,
                "compressed_size_bytes": comp.compressed_size_bytes,
                "compression_ratio_percent": comp.compression_ratio,
                "vector_dimensions": len(comp.vector),
                "prompt_payload": comp.prompt_payload,
            },
            "decision": {
                "strategy": plan.strategy.value,
                "parameters": plan.parameters,
                "reason": plan.reason,
                "confidence": plan.confidence,
            },
            "audit": audit.model_dump(mode="json") if audit else None,
            "execution": {
                "control_loop_implemented": False,
                "note": "MVP currently observes, compresses, decides and audits; actuator/measurer feedback remains experimental.",
            },
        }


SERVICE: ObserverService | None = None
STARTED_AT = time.time()


def get_service() -> ObserverService:
    global SERVICE
    if SERVICE is None:
        SERVICE = ObserverService()
    return SERVICE


def json_bytes(data: Any) -> bytes:
    return json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode("utf-8")


class Handler(BaseHTTPRequestHandler):
    server_version = "EdgeObserverMVP/0.1"

    def log_message(self, fmt: str, *args: Any) -> None:
        # Cloud Run captures stdout; keep logs useful but compact.
        print(f"{self.address_string()} - {fmt % args}", flush=True)

    def _send(self, status: int, body: Any, content_type: str = "application/json") -> None:
        raw = body if isinstance(body, bytes) else json_bytes(body)
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(raw)))
        self.send_header("Cache-Control", "no-store")
        self.end_headers()
        self.wfile.write(raw)

    def do_GET(self) -> None:  # noqa: N802
        if self.path.rstrip("/") == "/health":
            self._send(200, {
                "status": "ok",
                "service": "edge-observer",
                "uptime_s": round(time.time() - STARTED_AT, 3),
            })
            return
        if self.path.rstrip("/") == "/metrics":
            self._send(200, default_metrics.export_prometheus(), default_metrics.content_type())
            return
        if self.path.rstrip("/") == "/snapshot":
            self._send(200, default_metrics.snapshot())
            return
        self._send(404, {"error": "not_found"})

    def do_POST(self) -> None:  # noqa: N802
        if self.path.rstrip("/") != "/observe":
            self._send(404, {"error": "not_found"})
            return

        try:
            length = int(self.headers.get("Content-Length", "0"))
            if length <= 0 or length > 1_000_000:
                raise ValueError("Content-Length must be between 1 and 1,000,000 bytes")
            raw = self.rfile.read(length)
            payload = json.loads(raw.decode("utf-8"))
            if not isinstance(payload, dict):
                raise ValueError("JSON body must be an object")
            result = get_service().process(payload)
            self._send(200, result)
        except ValidationError as exc:
            self._send(422, {"error": "validation_error", "details": exc.errors()})
        except (ValueError, json.JSONDecodeError) as exc:
            self._send(400, {"error": "bad_request", "details": str(exc)})
        except Exception as exc:  # pragma: no cover - defensive HTTP boundary
            print(f"/observe failure: {exc!r}", file=sys.stderr, flush=True)
            self._send(500, {"error": "internal_error", "details": str(exc)})


def main() -> None:
    host = os.getenv("HOST", "0.0.0.0")
    port = int(os.getenv("PORT", "8080"))
    server = ThreadingHTTPServer((host, port), Handler)
    print(f"Edge Observer listening on http://{host}:{port}", flush=True)
    server.serve_forever()


if __name__ == "__main__":
    main()
