# Configurar alertas Prometheus — Edge Observer

## Requisitos

1. El observer expone métricas:
   ```bash
   make metrics   # http://localhost:9100/metrics
   ```
2. Prometheus scrapea ese endpoint.
3. Las reglas de `prometheus/alert_rules.yml` están cargadas.

## Arranque rápido (local)

```bash
# Terminal 1 — métricas del observer
cd edge-observer
make build && make metrics

# Terminal 2 — Prometheus (ejemplo)
prometheus --config.file=prometheus/prometheus.yml
# UI: http://localhost:9090
# Alerts: http://localhost:9090/alerts
```

Si Prometheus corre en otro host, cambia `targets` en `prometheus.yml` a la IP del observer.

## Alertas incluidas

| Alerta | Condición | `for` | Severidad |
|--------|-----------|-------|-----------|
| **EdgeObserverSaturation** | `saturation_alert == 1` | 1m | warning |
| **EdgeObserverSaturationCritical** | misma, sostenida | 5m | critical |
| **EdgeObserverManyAgentsInConflicto** | ≥3 agentes con regime=2 | 2m | warning |
| **EdgeObserverHighConflictoFraction** | fracción CONFLICTO ≥ 0.4 | 2m | warning |
| **EdgeObserverAgentHighFriction** | friction > 0.6 | 3m | warning |
| **EdgeObserverAgentLowSuccessRate** | success_rate < 0.7 (≥10 evt) | 5m | warning |
| **EdgeObserverAgentHighErrorRate** | error rate > 30% (5m) | 5m | warning |
| **EdgeObserverSensorLatencyHigh** | p99 sensor > 10 ms | 5m | warning |

## Enrutar a Alertmanager / Slack / PagerDuty

1. Descomenta el bloque `alerting:` en `prometheus.yml`.
2. Configura Alertmanager con receivers (Slack, email, PagerDuty, etc.).
3. Usa `severity` en labels para rutas distintas:

```yaml
# alertmanager.yml (ejemplo mínimo)
route:
  receiver: default
  group_by: [alertname, component]
  routes:
    - match:
        severity: critical
      receiver: pager
    - match:
        severity: warning
      receiver: slack

receivers:
  - name: default
    # ...
  - name: slack
    # slack_configs: [...]
  - name: pager
    # pagerduty_configs: [...]
```

## Ajuste de umbrales

Edita `prometheus/alert_rules.yml`:

- Flotas pequeñas: baja `count(... >= 3)` a 2.
- Tráfico alto: sube `edge_observer_conflicto_fraction` o el `for:`.
- Latencia del sensor: cambia `0.01` (10 ms) según tu hardware.

Los umbrales de **saturación interna** del detector (`SaturationConfig`) son independientes; las reglas Prometheus reaccionan a las métricas que ese detector ya publica.

## Verificar que las series existen

```promql
# En Prometheus → Graph
edge_observer_saturation_alert
edge_observer_agent_friction
edge_observer_fleet_active_agents
```

Si no aparecen, el scrape no está llegando a `/metrics` o aún no se ha procesado ningún evento.
