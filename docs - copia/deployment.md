# Instrucciones de despliegue — Edge Observer

Guía para poner en marcha el guardrail, las métricas y el stack de alertas (Prometheus / Grafana) en un entorno genérico.

## 1. Requisitos

| Componente | Versión mínima | Notas |
|------------|----------------|-------|
| Python | 3.10+ | 3.11 recomendado |
| gcc o clang | C99 | Solo para compilar el kernel SWAR |
| make | — | Opcional; los comandos se pueden lanzar a mano |
| Prometheus | 2.40+ | Para scrape y alertas |
| Grafana | 9+ | Para el dashboard |

Sistema operativo: Linux o macOS. En Windows usar WSL2.

## 2. Instalación local (desarrollo / prueba)

```bash
# Clonar o descomprimir el zip
cd edge-observer

# Dependencias Python
python3 -m venv .venv
source .venv/bin/activate          # Windows WSL: same
pip install -r requirements.txt

# Compilar kernel C
make build
# Equivalente manual Linux:
#   gcc -O3 -fPIC -shared core/swar_fleet.c -o core/libswar_fleet.so
# macOS:
#   clang -O3 -fPIC -shared core/swar_fleet.c -o core/libswar_fleet.dylib

# Validar métrica de fricción
make validate

# Demo del bucle + saturación + rendimiento
make demo
```

### Servidor de métricas

```bash
make metrics
# Escucha en 0.0.0.0:9100
#   GET /metrics   → Prometheus
#   GET /health    → liveness
#   GET /snapshot  → JSON
```

Comprobar:

```bash
curl -s http://localhost:9100/health
curl -s http://localhost:9100/metrics | head
```

## 3. Despliegue con Docker y Google Cloud Run

### 3.1 Dockerfile y Cloud Run

El repositorio incluye un `Dockerfile` multi-stage adaptado para Google Cloud Run:

1. Compila `libswar_fleet.so` dentro de la imagen
2. Instala dependencias Python y el servidor FastAPI/Uvicorn
3. Escucha dinámicamente en la variable de entorno `$PORT` (por defecto `8080`)

#### Despliegue en Google Cloud Run

```bash
# 1. Autenticarse y configurar GCP project
gcloud auth login
gcloud config set project YOUR_PROJECT_ID

# 2. Desplegar usando Cloud Build o Artifact Registry / gcloud run deploy
gcloud run deploy edge-observer \
  --source . \
  --region us-central1 \
  --allow-unauthenticated \
  --port 8080 \
  --set-env-vars GEMINI_API_KEY="your-optional-key"

# O usando Docker local / Google Artifact Registry:
docker build -t gcr.io/YOUR_PROJECT_ID/edge-observer:latest .
docker push gcr.io/YOUR_PROJECT_ID/edge-observer:latest

gcloud run deploy edge-observer \
  --image gcr.io/YOUR_PROJECT_ID/edge-observer:latest \
  --platform managed \
  --region us-central1 \
  --allow-unauthenticated
```

Endpoints disponibles en Cloud Run:
- `POST /observe` o `POST /telemetry` - Procesamiento de telemetría y ciclo cerrado
- `POST /config/agent` - Registro / actualización de switches y configuración por agente
- `PATCH /config/agent/{agent_id}` - Actualización parcial de switches de un agente
- `GET /config/agents` - Lista de configuraciones de agentes activos
- `GET /health` - Health check (Cloud Run liveness probe)
- `GET /metrics` - Formato Prometheus
- `GET /snapshot` - Snapshot JSON en tiempo real

#### Ejecución Docker local

```bash
docker build -t edge-observer:latest .
docker run --rm -p 8080:8080 -e PORT=8080 edge-observer:latest
```

### 3.2 Docker Compose (observer + Prometheus + Grafana)

```bash
docker compose up -d
```

Servicios por defecto:

| Servicio | URL |
|----------|-----|
| Edge Observer metrics | http://localhost:9100/metrics |
| Prometheus | http://localhost:9090 |
| Grafana | http://localhost:3000 (admin / admin) |

El dashboard se puede importar desde `grafana/edge-observer-dashboard.json`.

Detener:

```bash
docker compose down
```

## 4. Servicio systemd (Linux, sin Docker)

Crear `/etc/systemd/system/edge-observer.service`:

```ini
[Unit]
Description=Edge Observer metrics and guardrail
After=network.target

[Service]
Type=simple
User=edgeobs
Group=edgeobs
WorkingDirectory=/opt/edge-observer
Environment=PYTHONPATH=/opt/edge-observer
ExecStart=/opt/edge-observer/.venv/bin/python -m src.metrics_server --host 0.0.0.0 --port 9100
Restart=on-failure
RestartSec=5

# Hardening básico
NoNewPrivileges=true
PrivateTmp=true

[Install]
WantedBy=multi-user.target
```

Activar:

```bash
sudo useradd -r -s /bin/false edgeobs
sudo mkdir -p /opt/edge-observer
sudo cp -a . /opt/edge-observer/
sudo chown -R edgeobs:edgeobs /opt/edge-observer
cd /opt/edge-observer && sudo -u edgeobs python3 -m venv .venv && sudo -u edgeobs .venv/bin/pip install -r requirements.txt
sudo -u edgeobs make -C /opt/edge-observer build

sudo systemctl daemon-reload
sudo systemctl enable --now edge-observer
sudo systemctl status edge-observer
```

## 5. Configurar Prometheus

1. Copia o monta `prometheus/prometheus.yml` y `prometheus/alert_rules.yml`.
2. Ajusta el target al host donde corre el observer:

```yaml
scrape_configs:
  - job_name: edge-observer
    metrics_path: /metrics
    static_configs:
      - targets: ["edge-observer:9100"]   # nombre Docker / IP real
```

3. Arranca Prometheus:

```bash
prometheus --config.file=prometheus/prometheus.yml
```

4. Verifica en http://localhost:9090/targets que el job está **UP**.
5. Alertas: http://localhost:9090/alerts

Opcional — Alertmanager: descomenta el bloque `alerting:` en `prometheus.yml` y apunta a tu instancia.

## 6. Configurar Grafana

1. Añade un **datasource Prometheus** → URL de tu Prometheus (ej. `http://prometheus:9090`).
2. **Dashboards → Import** → sube `grafana/edge-observer-dashboard.json`.
3. Selecciona el datasource y confirma.

Detalle de paneles: `docs/grafana_dashboard.md`.

## 7. Integrar el observer en tu runtime de agentes

El servidor de métricas solo **expone** series. El bucle de control debe ejecutarse donde nacen los eventos de telemetría:

```python
from src.closed_loop import ClosedLoopOrchestrator
from src.telemetry_schema import TelemetryEvent
from src.metrics import default_metrics  # mismo proceso o registro compartido

orch = ClosedLoopOrchestrator()

# En cada tick / callback de tu agente:
event = TelemetryEvent(
    agent_id="agent-42",
    task_name="sync",
    status_mask=status_bits,
    payload_hash=payload_bits,
    latency_ms=elapsed_ms,
    error_count=n_errors,
)
result = orch.run_once(event)

if result.get("saturation") and result["saturation"].is_alert:
    # notificar, degradar flota, etc.
    ...
```

Si el bucle y el HTTP de métricas corren en **procesos distintos**, necesitas un backend de métricas compartido (p. ej. `prometheus_client` multiprocess mode o un pushgateway). En el despliegue por defecto se asume **mismo proceso** o que el orquestador empuja al colector que sirve `/metrics`.

## 8. Variables y puertos

| Variable / puerto | Default | Descripción |
|-------------------|---------|-------------|
| Metrics port | `9100` | `python -m src.metrics_server --port 9100` |
| Prometheus | `9090` | UI y API |
| Grafana | `3000` | UI |

No hay API keys obligatorias. No depende de proveedores cloud ni de LLMs.

## 9. Checklist de producción

- [ ] `make validate` pasa (AUC / separación de fricción)
- [ ] `libswar_fleet.so` (o `.dylib`) presente y cargable
- [ ] `/health` responde 200
- [ ] Prometheus target **UP**
- [ ] Al menos una alerta en estado inactivo (reglas cargadas)
- [ ] Dashboard Grafana con series visibles tras generar tráfico (`make demo`)
- [ ] Umbrales de `SaturationConfig` y de `alert_rules.yml` ajustados al tamaño de la flota
- [ ] Logs estructurados redirigidos a tu agregador (stdout JSON)

## 10. Solución de problemas

| Síntoma | Qué revisar |
|---------|-------------|
| `FileNotFoundError: C library` | `make build`; path en `primitive_observer._find_lib` |
| `/metrics` vacío de series de agente | Aún no se ha llamado `run_once`; genera eventos |
| Prometheus target DOWN | Firewall, bind host (`0.0.0.0`), path `/metrics` |
| Alertas no aparecen | `rule_files` en `prometheus.yml`; `promtool check rules` |
| Grafana sin datos | Datasource URL, intervalo de tiempo del dashboard, labels |

## Referencias en el repo

| Doc | Contenido |
|-----|-----------|
| `docs/saturation_alert.md` | Regla de saturación |
| `docs/agent_performance.md` | Métricas por agente |
| `docs/prometheus_alerts.md` | Reglas de alerta |
| `docs/grafana_dashboard.md` | Import del dashboard |
| `README.md` | Visión general y quick start |
