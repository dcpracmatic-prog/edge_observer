"""
Synthetic labeled telemetry for friction discrimination tests.
"""

from __future__ import annotations
import random
from typing import List, Tuple
from src.telemetry_schema import TelemetryEvent


def generate_healthy_event(agent_id: str = "healthy") -> TelemetryEvent:
    """Low friction: status and payload share most bits."""
    base = random.getrandbits(64)
    noise = random.getrandbits(8)
    return TelemetryEvent(
        agent_id=agent_id,
        task_name="normal_task",
        status_mask=base,
        payload_hash=base ^ noise,
        error_count=0,
        latency_ms=random.uniform(5, 40),
    )


def generate_degraded_event(agent_id: str = "degraded") -> TelemetryEvent:
    """High friction: status and payload are largely independent."""
    status = random.getrandbits(64)
    payload = random.getrandbits(64)
    return TelemetryEvent(
        agent_id=agent_id,
        task_name="failing_task",
        status_mask=status,
        payload_hash=payload,
        error_count=random.randint(3, 20),
        latency_ms=random.uniform(200, 2000),
        raw_logs="ERR timeout\n" * random.randint(2, 8),
    )


def generate_noisy_but_stable(agent_id: str = "noisy_stable") -> TelemetryEvent:
    """Intermediate case."""
    base = random.getrandbits(64)
    noise = random.getrandbits(16)
    return TelemetryEvent(
        agent_id=agent_id,
        task_name="noisy_task",
        status_mask=base,
        payload_hash=base ^ noise,
        error_count=random.randint(0, 2),
        latency_ms=random.uniform(30, 120),
    )


def build_labeled_dataset(n_per_class: int = 300) -> List[Tuple[TelemetryEvent, str]]:
    data: List[Tuple[TelemetryEvent, str]] = []
    for _ in range(n_per_class):
        data.append((generate_healthy_event(), "healthy"))
        data.append((generate_degraded_event(), "degraded"))
        data.append((generate_noisy_but_stable(), "noisy_stable"))
    random.shuffle(data)
    return data
