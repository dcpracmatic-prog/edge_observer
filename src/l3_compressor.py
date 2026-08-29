"""
Phase 4: Vector State Compression (L_3 Compressor).

Projects high-volume raw telemetry, logs, and telemetry events into dense
dimensional state vectors, compressing prompt context up to 90% before
sending data to upstream LLM API calls.
"""

from __future__ import annotations
import json
import numpy as np
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field

from src.telemetry_schema import TelemetryEvent, FrictionObservation


class CompressedStateVector(BaseModel):
    """Dense vector representation of system state."""
    agent_id: str
    task_name: str
    regime: str
    friction_score: float
    smoothed_score: float
    error_count: int
    vector: List[float] = Field(..., description="Dense 8-D normalized state vector")
    original_size_bytes: int
    compressed_size_bytes: int
    compression_ratio: float = Field(..., description="Compression ratio percentage (e.g. 85.5%)")
    prompt_payload: str


class L3Compressor:
    """
    Vector projection compressor (L_3).
    Converts multi-field TelemetryEvent + FrictionObservation into a compact
    dense spatial projection and token-efficient JSON payload.
    """

    def __init__(self, target_dimensions: int = 8):
        self.target_dimensions = target_dimensions

    def project_event(
        self,
        event: TelemetryEvent,
        observation: FrictionObservation,
    ) -> CompressedStateVector:
        raw_text = event.raw_logs or ""
        original_json = event.model_dump_json()
        original_bytes = len(original_json.encode("utf-8"))

        # Compute feature vector components (8-D)
        # 1. status_mask high population density
        sm_pop = bin(event.status_mask).count("1") / 64.0
        # 2. payload_hash entropy/popcount
        ph_pop = bin(event.payload_hash).count("1") / 64.0
        # 3. friction_score
        f_score = float(observation.friction_score)
        # 4. smoothed_score
        s_score = float(observation.smoothed_score)
        # 5. normalized latency (capped at 1000ms)
        lat_norm = min(float(event.latency_ms or 0.0) / 1000.0, 1.0)
        # 6. normalized error count
        err_norm = min(float(event.error_count) / 10.0, 1.0)
        # 7. jitter factor
        jitter = min(float(observation.jitter_factor), 1.0)
        # 8. log density / byte ratio
        log_density = min(len(raw_text) / 4096.0, 1.0)

        raw_vec = np.array([sm_pop, ph_pop, f_score, s_score, lat_norm, err_norm, jitter, log_density], dtype=np.float64)

        # L2 normalize vector
        norm = float(np.linalg.norm(raw_vec))
        norm_vec = (raw_vec / norm).tolist() if norm > 1e-9 else raw_vec.tolist()
        norm_vec = [round(v, 4) for v in norm_vec]

        # Compact structured representation for LLM prompt
        compact_payload = {
            "a": event.agent_id,
            "t": event.task_name,
            "r": observation.regime.value,
            "f": round(observation.friction_score, 4),
            "s": round(observation.smoothed_score, 4),
            "e": event.error_count,
            "v": norm_vec,
        }

        prompt_str = json.dumps(compact_payload, separators=(",", ":"))
        compressed_bytes = len(prompt_str.encode("utf-8"))

        ratio = (1.0 - (compressed_bytes / max(original_bytes, 1))) * 100.0
        ratio = max(0.0, round(ratio, 2))

        return CompressedStateVector(
            agent_id=event.agent_id,
            task_name=event.task_name,
            regime=observation.regime.value,
            friction_score=observation.friction_score,
            smoothed_score=observation.smoothed_score,
            error_count=event.error_count,
            vector=norm_vec,
            original_size_bytes=original_bytes,
            compressed_size_bytes=compressed_bytes,
            compression_ratio=ratio,
            prompt_payload=prompt_str,
        )


if __name__ == "__main__":
    from src.telemetry_schema import AgentRegime
    compressor = L3Compressor()
    evt = TelemetryEvent(
        agent_id="agent_test",
        task_name="heavy_job",
        status_mask=0xABCD1234EF567890,
        payload_hash=0x1234567890ABCDEF,
        raw_logs="[ERROR] Timeout connecting to database node 3\n" * 10,
        latency_ms=450.0,
        error_count=4,
    )
    obs = FrictionObservation(
        event_id=evt.event_id,
        friction_score=0.625,
        smoothed_score=0.550,
        regime=AgentRegime.INESTABLE,
        jitter_factor=0.63,
        hist_n_used=24,
    )
    res = compressor.project_event(evt, obs)
    print("Original size  :", res.original_size_bytes, "bytes")
    print("Compressed size:", res.compressed_size_bytes, "bytes")
    print("Compression    :", res.compression_ratio, "%")
    print("Vector         :", res.vector)
    print("Prompt Payload :", res.prompt_payload)
