"""
Phase 5: Reasoning Agent / LLM Controller for Self-Healing Fleet Reconfiguration.

Analyzes bare-metal telemetries, compressed vectors, and friction observations under
INESTABLE or CONFLICTO regimes to dynamically emit JSON-structured reconfiguration plans.
Can operate using standard rule-based heuristics or remote LLM (Gemini API) reasoning.
"""

from __future__ import annotations
import os
import json
import logging
from typing import Dict, Any, Optional

from src.telemetry_schema import (
    TelemetryEvent,
    FrictionObservation,
    ReconfigurationPlan,
    AgentRegime,
    ActionStrategy,
)
from src.control_loop import Controller
from src.l3_compressor import L3Compressor, CompressedStateVector

logger = logging.getLogger("edge_observer.llm_controller")


class AgenticLLMController(Controller):
    """
    Reasoning Agent Controller (Phase 5).
    Evaluates system friction observations and generates self-healing action strategies.
    Integrates with Google Gemini / ADK when API key is provided, falling back to deterministic reasoning.
    """

    def __init__(self, api_key: Optional[str] = None, model_name: str = "gemini-1.5-flash"):
        self.api_key = api_key or os.getenv("GEMINI_API_KEY")
        self.model_name = model_name
        self.compressor = L3Compressor()

    def decide(self, observation: FrictionObservation, event: TelemetryEvent) -> ReconfigurationPlan:
        # Phase 4 compression for prompt optimization
        compressed: CompressedStateVector = self.compressor.project_event(event, observation)

        if observation.regime == AgentRegime.ESTABLE:
            return ReconfigurationPlan(
                event_id=observation.event_id,
                strategy=ActionStrategy.DIRECT_EXECUTION,
                parameters={"batch_size": 32, "concurrency": 4},
                reason="System ESTABLE — optimal bare-metal throughput.",
                confidence=0.98,
            )

        # Handle INESTABLE or CONFLICTO regimes
        if self.api_key:
            try:
                return self._call_gemini_reasoning(observation, event, compressed)
            except Exception as err:
                logger.warning(f"Gemini API call failed ({err}), falling back to internal reasoning engine.")

        return self._heuristic_reasoning(observation, event, compressed)

    def _heuristic_reasoning(
        self,
        obs: FrictionObservation,
        evt: TelemetryEvent,
        compressed: CompressedStateVector,
    ) -> ReconfigurationPlan:
        if obs.regime == AgentRegime.INESTABLE:
            if evt.error_count > 3:
                strategy = ActionStrategy.REDUCIR_CONCURRENCIA
                params = {"max_concurrency": 2, "retry_backoff_ms": 200, "chunk_size": 16}
                reason = "INESTABLE with errors: reducing concurrency and increasing backoff."
                conf = 0.88
            else:
                strategy = ActionStrategy.INTERCALAR_INTERVALOS
                params = {"intervalo_ms": 150, "max_retries": 3}
                reason = "INESTABLE jitter: spacing interval requests."
                conf = 0.85
        else:  # CONFLICTO
            if evt.latency_ms and evt.latency_ms > 500:
                strategy = ActionStrategy.MIGRAR_A_BATCH
                params = {"batch_size": 8, "drain_queue": True, "throttle_ms": 500}
                reason = "CONFLICTO high-latency: migrating workload to batch processing."
                conf = 0.92
            else:
                strategy = ActionStrategy.BLOQUEAR
                params = {"quarantine_seconds": 30, "fallback_agent": "backup_agent"}
                reason = "CONFLICTO high-friction panic: quarantining agent."
                conf = 0.95

        return ReconfigurationPlan(
            event_id=obs.event_id,
            strategy=strategy,
            parameters=params,
            reason=f"[Agentic Reasoning] {reason} (Vector payload: {compressed.compressed_size_bytes}B)",
            confidence=conf,
        )

    def _call_gemini_reasoning(
        self,
        obs: FrictionObservation,
        evt: TelemetryEvent,
        compressed: CompressedStateVector,
    ) -> ReconfigurationPlan:
        import urllib.request
        url = f"https://generativelanguage.googleapis.com/v1beta/models/{self.model_name}:generateContent?key={self.api_key}"
        
        prompt_text = (
            f"You are the Edge Observer AI Reasoning Controller. System state vector payload:\n"
            f"{compressed.prompt_payload}\n\n"
            f"Select strategy from: DIRECT_EXECUTION, INTERCALAR_INTERVALOS, REDUCIR_CONCURRENCIA, "
            f"PARALELIZAR_EN_CHUNKS, MIGRAR_A_BATCH, BLOQUEAR.\n"
            f"Respond strictly in JSON: {{\x22strategy\x22: \x22...\x22, \x22reason\x22: \x22...\x22, \x22confidence\x22: 0.9, \x22parameters\x22: {{...}}}}"
        )

        req_data = json.dumps({"contents": [{"parts": [{"text": prompt_text}]}]}).encode("utf-8")
        req = urllib.request.Request(url, data=req_data, headers={"Content-Type": "application/json"})
        
        with urllib.request.urlopen(req, timeout=5) as resp:
            data = json.loads(resp.read().decode("utf-8"))
            content = data["candidates"][0]["content"]["parts"][0]["text"]
            # Clean json fences if present
            content = content.strip()
            if content.startswith("```json"):
                content = content[7:-3].strip()
            parsed = json.loads(content)
            
            return ReconfigurationPlan(
                event_id=obs.event_id,
                strategy=ActionStrategy(parsed["strategy"]),
                parameters=parsed.get("parameters", {}),
                reason=f"[Gemini ADK] {parsed.get('reason', 'Reconfigured by Gemini')}",
                confidence=float(parsed.get("confidence", 0.9)),
            )


if __name__ == "__main__":
    from src.telemetry_schema import AgentRegime
    controller = AgenticLLMController()
    evt = TelemetryEvent(
        agent_id="ag_001",
        task_name="llm_inference",
        status_mask=0xFF00FF00FF00FF00,
        payload_hash=0x00FF00FF00FF00FF,
        latency_ms=650.0,
        error_count=5,
    )
    obs = FrictionObservation(
        event_id=evt.event_id,
        friction_score=0.75,
        smoothed_score=0.72,
        regime=AgentRegime.CONFLICTO,
        jitter_factor=0.82,
        hist_n_used=30,
    )
    plan = controller.decide(obs, evt)
    print("Plan Event ID:", plan.event_id)
    print("Strategy     :", plan.strategy.value)
    print("Confidence   :", plan.confidence)
    print("Reason       :", plan.reason)
    print("Parameters   :", plan.parameters)
