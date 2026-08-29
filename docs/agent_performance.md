# Métricas de rendimiento de agentes

## Qué se mide

Por cada agente y a nivel de flota:

| Métrica | Descripción |
|---------|-------------|
| `events` | Eventos de telemetría procesados |
| `avg_latency_ms` | Latencia media reportada por el agente |
| `avg_friction` | Fricción SWAR media |
| `error_rate` | Errores / eventos |
| `success_rate` | Ejecuciones directas + impactos exitosos / total de decisiones |
| `regime_counts` | Tiempo relativo en ESTABLE / INESTABLE / CONFLICTO |
| `direct_executions` | Veces que se dejó pasar sin reconfigurar |
| `reconfigurations` | Veces que se aplicó un plan |
| `impact_success` / `impact_failure` | Resultado del cierre del bucle |

Flota:

| Métrica | Descripción |
|---------|-------------|
| `active_agents` | Agentes vistos |
| `total_events` | Eventos totales |
| `throughput_eps` | Eventos por segundo desde el arranque |

## Series Prometheus

| Serie | Labels | Tipo |
|-------|--------|------|
| `edge_observer_agent_events_total` | `agent_id` | Counter |
| `edge_observer_agent_errors_total` | `agent_id` | Counter |
| `edge_observer_agent_latency_ms` | `agent_id` | Histogram |
| `edge_observer_agent_friction` | `agent_id` | Gauge |
| `edge_observer_agent_regime` | `agent_id` | Gauge (0/1/2) |
| `edge_observer_agent_success_rate` | `agent_id` | Gauge |
| `edge_observer_fleet_events_per_second` | — | Gauge |
| `edge_observer_fleet_active_agents` | — | Gauge |

## API en código

```python
orch = ClosedLoopOrchestrator()
orch.run_once(event)

# Un agente
print(orch.perf.agent_snapshot("Agent_01"))

# Flota
print(orch.perf.fleet_snapshot())

# Ranking
print(orch.perf.top_by_friction(5))
print(orch.perf.top_by_error_rate(5))
```

## Consultas Grafana / Prometheus útiles

```promql
# Agentes con peor fricción
topk(5, edge_observer_agent_friction)

# Tasa de error por agente
rate(edge_observer_agent_errors_total[5m])
  / rate(edge_observer_agent_events_total[5m])

# Throughput de flota
edge_observer_fleet_events_per_second

# Agentes en CONFLICTO (regime == 2)
count(edge_observer_agent_regime == 2)
```
