# Edge Observer — Self-Calibrating Guardrail Engine

Portable, low-latency observation and control layer for agent telemetry.

**Core idea:** a bare-metal C sensor (SWAR) measures friction on agent state masks, an adaptive membrane (Schmitt-trigger hysteresis) decides the regime, and a closed loop (observe → decide → act → measure) applies reconfiguration plans with measurable impact.

No dependency on any cloud provider, LLM vendor, or mobile platform.

## Architecture

```
TelemetryEvent
      │
      ▼
┌─────────────────────┐
│  SWAR C Kernel      │  bit-level friction / noise  (< 1 µs)
└─────────┬───────────┘
          │
          ▼
┌─────────────────────┐
│  AOM Membrane       │  hysteresis → ESTABLE / INESTABLE / CONFLICTO
└─────────┬───────────┘
          │
          ▼
┌─────────────────────┐
│  Controller         │  deterministic reconfiguration plan
└─────────┬───────────┘
          │
          ▼
┌─────────────────────┐
│  Actuator + Measurer│  apply plan → measure delta friction
└─────────┬───────────┘
          │
          ▼
┌─────────────────────┐
│  MetricsCollector   │  Prometheus / JSON / structured logs
└─────────────────────┘
```

At startup the DSP profiler extracts a hardware jitter signature `[C, B, G, A_adapt]` and auto-tunes the membrane window (`hist_n`) and sampling intervals.

## Project layout

```
edge-observer/
├── core/
│   └── swar_fleet.c          # C99 SWAR kernel
├── src/
│   ├── telemetry_schema.py   # versioned contracts (v1)
│   ├── dsp_profiler.py       # jitter signature calibrator
│   ├── primitive_observer.py # BareMetalEngine + DynamicAOMMembrane
│   ├── control_loop.py       # Sensor / Controller / Actuator / Measurer interfaces
│   ├── closed_loop.py        # full observe-decide-act-measure orchestrator
│   ├── metrics.py            # MetricsCollector (Prometheus + fallback)
│   └── metrics_server.py     # HTTP /metrics /health /snapshot
├── validation/
│   ├── friction_dataset.py
│   └── evaluate_friction.py
├── scripts/
│   └── build_and_run.sh
├── Makefile
├── requirements.txt
└── README.md
```

## Quick start

```bash
# 1. Install Python deps
pip install -r requirements.txt

# 2. Compile the C kernel
make build

# 3. Run discrimination validation
make validate

# 4. Run the closed-loop demo (mocks + metrics)
make demo

# 5. Start metrics endpoint (Prometheus-compatible)
make metrics
# → http://localhost:9100/metrics
# → http://localhost:9100/health
# → http://localhost:9100/snapshot
```

## Monitoring integration

| Endpoint / sink | Format | Compatible with |
|-----------------|--------|-----------------|
| `GET /metrics` | Prometheus text | Prometheus, Grafana Agent, VictoriaMetrics, Datadog agent |
| `GET /snapshot` | JSON | Custom dashboards, debugging |
| Structured logs | JSON lines | ELK, Loki, CloudWatch Logs, any log shipper |

### Key series

- `edge_observer_friction_score` (histogram)
- `edge_observer_smoothed_score` (gauge)
- `edge_observer_regime` (gauge: 0=ESTABLE, 1=INESTABLE, 2=CONFLICTO)
- `edge_observer_regime_transitions_total` (counter)
- `edge_observer_plans_total{strategy=...}` (counter)
- `edge_observer_impact_success_total` / `impact_failure_total`
- `edge_observer_delta_friction` (histogram)
- `edge_observer_sensor_latency_seconds` (histogram)
- `edge_observer_factor_ruido` / `edge_observer_hist_n` (gauges)

### Prometheus scrape example

```yaml
scrape_configs:
  - job_name: edge-observer
    static_configs:
      - targets: ["localhost:9100"]
```

### Grafana (quick)

Import a dashboard that queries the series above, or use Explore with:

```
rate(edge_observer_regime_transitions_total[5m])
histogram_quantile(0.95, rate(edge_observer_friction_score_bucket[5m]))
```

## Design contracts (v1)

- **TelemetryEvent** — only allowed input shape.
- **FrictionObservation** — sensor output.
- **ReconfigurationPlan** — controller output.
- **ImpactMeasurement** — measurer output (closes the loop).

Any change to these models must bump `schema_version`.

## Acceptance criteria for the SWAR friction metric

- AUC-ROC ≥ 0.85 on the synthetic healthy / degraded dataset
- Mean friction separation (degraded − healthy) ≥ 0.25

Run `make validate` to check.

## What this is / is not

**Is:** a portable guardrail sensor + adaptive regime controller + closed control loop + monitoring hooks.

**Is not:** an LLM orchestrator, a morphological optimizer, a quantum simulator, or a cloud-specific service.

## License

MIT (or project-specific).

## Deployment

See **[docs/deployment.md](docs/deployment.md)** for:

- Local install
- Docker / Docker Compose (observer + Prometheus + Grafana)
- systemd service
- Prometheus & Grafana setup checklist
