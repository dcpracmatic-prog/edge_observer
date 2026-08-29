# Regla de alerta de saturación

## Objetivo

Detectar patrones de saturación a nivel de agentes/aplicación (brotes de CONFLICTO, tasa alta de eventos, muchos agentes degradados) que suelen acompañar abusos o denegaciones de servicio a la capa de agentes.

No es un detector de DDoS de red.

## Regla (determinista)

En una **ventana deslizante** de `window_seconds` (por defecto 30 s), se evalúa tras cada observación:

La alerta se activa si hay al menos `min_events_in_window` observaciones **y** se cumple **cualquiera** de:

1. **Agentes en CONFLICTO / fricción alta**  
   Número de agentes distintos con régimen `CONFLICTO` **o** `friction >= high_friction_threshold`  
   ≥ `min_agents_in_conflicto`

2. **Fracción de CONFLICTO**  
   `(observaciones en CONFLICTO) / (total en ventana)`  
   ≥ `min_conflicto_fraction`

3. **Tasa de eventos**  
   `events_per_second` en la ventana  
   ≥ `max_events_per_second`

## Parámetros por defecto

| Parámetro | Default | Significado |
|-----------|---------|-------------|
| `window_seconds` | 30 | Ventana deslizante |
| `min_agents_in_conflicto` | 3 | Agentes distintos degradados |
| `min_conflicto_fraction` | 0.40 | 40 % de obs en CONFLICTO |
| `min_events_in_window` | 10 | Mínimo de muestras para evaluar |
| `max_events_per_second` | 50 | Pico de tasa |
| `high_friction_threshold` | 0.60 | Fricción “alta” aunque aún no sea CONFLICTO |

Ajustar según el tamaño de la flota y el tráfico normal.

## Métricas Prometheus

| Serie | Tipo | Descripción |
|-------|------|-------------|
| `edge_observer_saturation_alert` | Gauge | 1 = alerta activa, 0 = normal |
| `edge_observer_conflicto_fraction` | Gauge | Fracción CONFLICTO en la ventana |
| `edge_observer_agents_in_conflicto` | Gauge | Agentes distintos degradados |
| `edge_observer_events_per_second` | Gauge | Tasa de observaciones |
| `edge_observer_saturation_alerts_total` | Counter | Veces que se activó la alerta |

## Ejemplo de alerta Prometheus

```yaml
groups:
  - name: edge-observer
    rules:
      - alert: EdgeObserverSaturation
        expr: edge_observer_saturation_alert == 1
        for: 1m
        labels:
          severity: warning
        annotations:
          summary: "Saturación detectada en Edge Observer"
          description: "Fracción CONFLICTO o agentes degradados por encima del umbral."
```

## Integración en el bucle

`ClosedLoopOrchestrator` llama a `SaturationDetector.update()` tras cada `observe()`.  
Si `state.is_alert` es verdadero, se registra en log y queda disponible en el resultado de `run_once()` bajo la clave `saturation`.

## Uso programático

```python
from src.saturation_alert import SaturationDetector, SaturationConfig
from src.closed_loop import ClosedLoopOrchestrator

cfg = SaturationConfig(min_agents_in_conflicto=5, window_seconds=60)
orch = ClosedLoopOrchestrator(saturation_config=cfg)

result = orch.run_once(event)
if result["saturation"].is_alert:
    # notificar, escalar, o forzar BLOQUEAR
    ...
```
