"""
Phase 6: Post-Generation Syntactic & Semantic Audit Guardrail (text_observe).

Evaluates the coherence, noise score, and integrity of LLM/sub-agent outputs
before they are consumed downstream, using bare-metal SWAR text noise profiling.
"""

from __future__ import annotations
import json
import logging
from typing import Dict, Any, List, Optional
from pydantic import BaseModel, Field

from src.primitive_observer import BareMetalEngine

logger = logging.getLogger("edge_observer.text_observe")


class AuditResult(BaseModel):
    """Output of post-generation text audit."""
    is_valid: bool
    text_length: int
    noise_score: float = Field(..., description="Bare-metal SWAR bit-noise score (0.0 to 1.0)")
    passed_guardrails: List[str]
    failed_guardrails: List[str]
    audit_summary: str


class TextObserveGuardrail:
    """
    Phase 6 text_observe guardrail engine.
    Applies bare-metal text noise analysis + format integrity checks.
    """

    def __init__(
        self,
        max_noise_threshold: float = 0.65,
        min_length: int = 5,
        max_length: int = 65536,
    ):
        self.engine = BareMetalEngine()
        self.max_noise_threshold = max_noise_threshold
        self.min_length = min_length
        self.max_length = max_length

    def audit_output(
        self,
        text: str,
        expected_format: Optional[str] = None,
        max_noise_threshold: Optional[float] = None,
    ) -> AuditResult:
        threshold = max_noise_threshold if max_noise_threshold is not None else self.max_noise_threshold
        if not text:
            return AuditResult(
                is_valid=False,
                text_length=0,
                noise_score=1.0,
                passed_guardrails=[],
                failed_guardrails=["non_empty"],
                audit_summary="Output text is empty or None",
            )

        length = len(text)
        passed = []
        failed = []

        # 1. Bare-metal SWAR noise profiling
        noise = self.engine.evaluate_text_noise(text)
        if noise <= threshold:
            passed.append("swar_noise_threshold")
        else:
            failed.append(f"swar_noise_exceeded ({noise:.4f} > {threshold})")

        # 2. Length boundary check
        if self.min_length <= length <= self.max_length:
            passed.append("length_boundary")
        else:
            failed.append(f"length_out_of_bounds ({length})")

        # 3. Format validation (e.g. JSON integrity if requested)
        if expected_format == "json":
            try:
                json.loads(text)
                passed.append("json_syntax_valid")
            except Exception as err:
                failed.append(f"json_syntax_invalid: {err}")

        is_valid = len(failed) == 0
        summary = "PASSED: Text passed all post-generation audit guardrails." if is_valid else f"REJECTED: Failed {len(failed)} guardrails: {', '.join(failed)}"

        return AuditResult(
            is_valid=is_valid,
            text_length=length,
            noise_score=round(noise, 4),
            passed_guardrails=passed,
            failed_guardrails=failed,
            audit_summary=summary,
        )


if __name__ == "__main__":
    auditor = TextObserveGuardrail()

    clean_text = '{"status": "ok", "action": "reconfigure", "concurrency": 2}'
    result1 = auditor.audit_output(clean_text, expected_format="json")
    print("Clean Text Audit:")
    print("  is_valid   :", result1.is_valid)
    print("  noise_score:", result1.noise_score)
    print("  summary    :", result1.audit_summary)

    corrupted_text = "???\x00\x01\x02\xFF\xFEERR!!!###@@@$$$%%%^^^&&&***((("
    result2 = auditor.audit_output(corrupted_text, expected_format="json")
    print("\nCorrupted Text Audit:")
    print("  is_valid   :", result2.is_valid)
    print("  noise_score:", result2.noise_score)
    print("  summary    :", result2.audit_summary)
