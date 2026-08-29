"""Three-scenario reproducible benchmark for the Edge Observer MVP.

Scenarios:
  healthy       low-friction telemetry
  noisy_stable  moderate/noisy but stable telemetry
  degraded     high-friction telemetry

Outputs JSON to stdout and optionally to --output.
"""
from __future__ import annotations

import argparse
import json
import os
import statistics
import sys
import time
from typing import Callable

ROOT = os.path.dirname(os.path.dirname(os.path.abspath(__file__)))
if ROOT not in sys.path:
    sys.path.insert(0, ROOT)

from src.closed_loop import ClosedLoopOrchestrator
from validation.friction_dataset import (
    generate_degraded_event,
    generate_healthy_event,
    generate_noisy_but_stable,
)


def run_scenario(name: str, generator: Callable[[str], object], n: int, orchestrator: ClosedLoopOrchestrator) -> dict:
    latencies_ms: list[float] = []
    frictions: list[float] = []
    smoothed: list[float] = []
    reductions: list[float] = []
    regimes: dict[str, int] = {}
    strategies: dict[str, int] = {}

    for i in range(n):
        event = generator(f"bench_{name}_{i}")
        t0 = time.perf_counter()
        obs, comp, plan, audit = orchestrator.process_telemetry_event(event)
        elapsed_ms = (time.perf_counter() - t0) * 1000.0
        latencies_ms.append(elapsed_ms)
        frictions.append(obs.friction_score)
        smoothed.append(obs.smoothed_score)
        reductions.append(comp.compression_ratio)
        regimes[obs.regime.value] = regimes.get(obs.regime.value, 0) + 1
        strategies[plan.strategy.value] = strategies.get(plan.strategy.value, 0) + 1

    latencies_sorted = sorted(latencies_ms)
    p95_idx = min(len(latencies_sorted) - 1, max(0, int(round(0.95 * len(latencies_sorted))) - 1))

    return {
        "scenario": name,
        "samples": n,
        "mean_latency_ms": round(statistics.mean(latencies_ms), 4),
        "p95_latency_ms": round(latencies_sorted[p95_idx], 4),
        "throughput_events_per_second": round(n / (sum(latencies_ms) / 1000.0), 2),
        "mean_friction": round(statistics.mean(frictions), 4),
        "mean_smoothed_friction": round(statistics.mean(smoothed), 4),
        "mean_compression_reduction_percent": round(statistics.mean(reductions), 2),
        "regimes": regimes,
        "strategies": strategies,
    }


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--samples", type=int, default=30)
    parser.add_argument("--output", default="docs/mvp_benchmark.json")
    args = parser.parse_args()

    scenarios = [
        ("healthy", generate_healthy_event),
        ("noisy_stable", generate_noisy_but_stable),
        ("degraded", generate_degraded_event),
    ]

    results = {
        "benchmark": "Edge Observer MVP — 3 scenarios",
        "samples_per_scenario": args.samples,
        "environment": {
            "python": sys.version.split()[0],
            "platform": sys.platform,
        },
        "results": [run_scenario(name, gen, args.samples, ClosedLoopOrchestrator()) for name, gen in scenarios],
        "claim_boundary": {
            "demonstrated": ["C/SWAR execution", "AOM state tracking", "L3 compression", "decision generation", "post-output audit"],
            "not_demonstrated": ["real-world fault generalization", "actuator/measurer feedback", "production self-healing", "fixed Gbps throughput"],
        },
    }

    raw = json.dumps(results, indent=2, ensure_ascii=False)
    print(raw)
    if args.output:
        os.makedirs(os.path.dirname(args.output) or ".", exist_ok=True)
        with open(args.output, "w", encoding="utf-8") as f:
            f.write(raw + "\n")
        print(f"\nSaved: {args.output}", file=sys.stderr)


if __name__ == "__main__":
    main()
