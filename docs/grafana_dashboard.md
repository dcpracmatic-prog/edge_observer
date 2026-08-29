# Visualizar alertas en Grafana

## Qué incluye el dashboard

Archivo: `grafana/edge-observer-dashboard.json`

| Sección | Paneles |
|---------|---------|
| **Estado de alertas / saturación** | Saturation Alert (OK/SATURACIÓN), agentes en CONFLICTO, fracción CONFLICTO, evt/s, contador de alertas, agentes activos |
| **Fricción y regímenes** | Serie temporal de fricción por agente + régimen (0/1/2) |
| **Rendimiento** | Success rate, tasa de errores, latencia p50, throughput flota + sensor p99 |
| **Alertas Prometheus** | Tabla `ALERTS{component="edge-observer"}` (firing / pending) |

Refresh por defecto: **10s**.

## Importar en Grafana

1. Grafana → **Dashboards** → **New** → **Import**
2. Sube `grafana/edge-observer-dashboard.json` o pega el contenido
3. Elige el **datasource Prometheus** que scrapea el Edge Observer (`:9100`)
4. Import

El dashboard usa la variable `${datasource}` para no hardcodear el UID de Prometheus.

## Requisitos previos

```bash
# Observer exponiendo métricas
make metrics   # http://localhost:9100/metrics

# Prometheus con las reglas cargadas
prometheus --config.file=prometheus/prometheus.yml
```

Grafana debe tener un datasource Prometheus apuntando a tu Prometheus  
(ej. `http://localhost:9090`).

## Ver alertas en la UI de Grafana

Además del panel de tabla del dashboard:

1. **Alerting** → **Alert rules** (si usas Grafana Alerting unificado y has provisionado reglas), o
2. Confía en Prometheus Alertmanager y visualiza el estado vía la query:

```promql
ALERTS{component="edge-observer"}
ALERTS{alertname=~"EdgeObserver.*"}
```

Estados típicos:
- `alertstate="pending"` — condición cumplida, aún no cumple el `for`
- `alertstate="firing"` — alerta activa

## Contact points (opcional)

Si usas **Grafana Alerting** en lugar de (o además de) Alertmanager:

1. **Alerting** → **Contact points** → Slack / Email / PagerDuty
2. **Notification policies** → enruta por label `severity=critical|warning`

Las reglas definidas en `prometheus/alert_rules.yml` siguen siendo evaluadas por Prometheus; Grafana solo las visualiza vía la métrica `ALERTS`.

## Generar tráfico de demo para ver paneles vivos

```bash
# Terminal 1
make metrics

# Terminal 2 — genera observaciones y métricas
make demo
# o un loop:
PYTHONPATH=. python -c "
from src.closed_loop import ClosedLoopOrchestrator
from src.saturation_alert import SaturationConfig
from validation.friction_dataset import generate_healthy_event, generate_degraded_event
cfg = SaturationConfig(min_agents_in_conflicto=2, min_events_in_window=5, high_friction_threshold=0.45)
orch = ClosedLoopOrchestrator(saturation_config=cfg)
for _ in range(5):
    orch.run_once(generate_healthy_event())
for i in range(20):
    orch.run_once(generate_degraded_event(agent_id=f'deg_{i%5}'))
print('done', orch.saturation.state.is_alert)
"
```

Luego abre el dashboard: deberías ver el stat de saturación en rojo y las series de fricción subir.
