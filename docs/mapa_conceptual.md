# Mapa Conceptual y Arquitectura Lógica
## Edge AI Observer & Optimization Engine

Este documento detalla la arquitectura, lógica operacional y flujo de datos del **Edge AI Observer & Optimization Engine**. El sistema actúa como una capa intermedia autónoma (*guardrail sensor + adaptive controller*) entre la infraestructura física/telemetría bare-metal y los agentes/modelos de lenguaje (LLMs).

---

## 1. Mapa Conceptual General

```
                                  [ FLUJO DE TELEMETRÍA / DATO CRUDO ]
                                                   │
                                                   ▼
 ┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
 │ FASE 1: PROFILING DSP DE HARDWARE (dsp_profiler.py)                                              │
 │ Captura firma inicial [C, B, G, A_adapt] a partir de latencias t -> Modula factor_ruido         │
 └─────────────────────────────────────────────────┬────────────────────────────────────────────────┘
                                                   │
                                                   ▼
 ┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
 │ FASE 2: INGESTA BARE-METAL / SWAR C KERNEL (swar_fleet.c)                                        │
 │ Procesa registros de 64-bit en microsegundos (< 1 µs) mediante bitwise SWAR branchless            │
 │ Calcula la métrica de Fricción / Ruido de Bits (Fricción SWAR)                                   │
 └─────────────────────────────────────────────────┬────────────────────────────────────────────────┘
                                                   │
                                                   ▼
 ┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
 │ FASE 3: MEMBRANA ADAPTATIVA AOM (primitive_observer.py)                                           │
 │ Filtro Anti-Chatter (Disparo Schmitt + Histéresis) sobre ventana adaptativa hist_n               │
 │ Evalúa estado / régimen operativo: [ ESTABLE | INESTABLE | CONFLICTO ]                            │
 └─────────────────────────┬───────────────────────────────────────────────┬────────────────────────┘
                           │                                               │
               (Régimen ESTABLE)                               (Régimen INESTABLE / CONFLICTO)
                           │                                               │
                           ▼                                               ▼
 ┌──────────────────────────────────────────┐    ┌──────────────────────────────────────────────────┐
 │ FASE 4: COMPRESIÓN VECTORIAL L3          │    │ FASE 5: CONTROLADOR Y BUCLE DE AUTOSANACIÓN     │
 │ Proyección densa de estado (l3_compressor)│    │ (closed_loop.py / llm_controller.py)             │
 │ Comprime prompts/logs (hasta -90% tokens)│    │ Genera e implementa Plan de Reconfiguración      │
 └─────────────────────────┬────────────────┘    │ (THROTTLE, BATCH_REDUCE, OFFLOAD, PAUSE)         │
                           │                     └─────────────────────────┬────────────────────────┘
                           │                                               │
                           └───────────────────────┬───────────────────────┘
                                                   │
                                                   ▼
 ┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
 │ FASE 6: AUDITORÍA Y GUARDRAIL DE SALIDA (text_observe.py)                                        │
 │ Verifica densidad de ruido semántico/sintáctico en respuestas pre/post despacho                 │
 └─────────────────────────────────────────────────┬────────────────────────────────────────────────┘
                                                   │
                                                   ▼
 ┌──────────────────────────────────────────────────────────────────────────────────────────────────┐
 │ MONITOREO Y OBSERVABILIDAD (metrics.py / metrics_server.py)                                       │
 │ Exposición PromQL (/metrics) + Snapshot JSON (/snapshot) + Logs Estructurados JSON lines         │
 └──────────────────────────────────────────────────────────────────────────────────────────────────┘
```

---

## 2. Diagrama de Secuencia y Lógica de Decisiones (Mermaid)

```mermaid
graph TD
    A[Telemetría Cruda / Evento] --> B[SWAR C Kernel: swar_fleet.c]
    B -->|Score Fricción & Latencia < 1µs| C[AOM Membrane: primitive_observer.py]
    
    subgraph S_DSP [DSP Hardware Profiling]
        DSP[dsp_profiler.py] -->|Firma C, B, G, A_adapt| C
    end

    C -->|Filtro Histéresis & Sliding Window| D{Evaluación de Régimen}
    
    D -->|ESTABLE score < 0.35| E[L3 Compressor: l3_compressor.py]
    E -->|Prompt Comprimido| F[Despacho Normal LLM / Agentes]
    
    D -->|INESTABLE 0.35 - 0.70| G[Controller / Autosanación: closed_loop.py]
    D -->|CONFLICTO score > 0.70| G
    
    G -->|Planes: THROTTLE, BATCH_REDUCE, OFFLOAD, PAUSE| H[Actuator & Measurer]
    H -->|Mide Delta Fricción| I[Closed Loop Feedback]
    I -->|Métricas & Log| C

    F --> J[Guardrail Post-Generación: text_observe.py]
    J -->|Aprobado / Filtrado| K[Respuesta Final]
```

---

## 3. Detalle Paso a Paso de las 6 Fases

### 1. Profiling DSP de Hardware ($\tau$)
- **Propósito:** Mide el comportamiento intrínseco del hardware (latencias de ejecución, varianza, colas) para calibrar el observador según el entorno actual (servidor, nube, Termux/Edge).
- **Entradas/Salidas:**
  - Entrada: Micro-benchmark de latencias $\tau \in \mathbb{R}^N$ ($\mu s$).
  - Salida: Firma vectorial $[C, B, G, A_{\text{adapt}}]$ y `factor_ruido`.
- **Modulación AOM:**
  - $hist\_n = 12 + \lfloor 48 \times factor\_ruido \rfloor \in [12, 60]$ muestras.
  - $intervalo\_s = 5 + \lfloor 15 \times factor\_ruido \rfloor \in [5, 20]$ segundos.

### 2. Ingesta Bare-Metal y Kernel SWAR (C)
- **Propósito:** Inspección ultra-rápida y determinista de máscaras de estado de los agentes a nivel de bit.
- **Mecanismo:** Procesamiento *branchless* sobre palabras de 64 bits (`uint64_t`) utilizando SWAR (*SIMD Within A Register*).
- **Operación Clave:** `swar_friction_64` calcula la fricción como densidad de colisiones/desalineamiento mediante operaciones bitwise y `popcount`.

### 3. Membrana Adaptativa AOM (*Adaptive Observability Membrane*)
- **Propósito:** Evita oscilaciones rápidas de estado (*chatter*) causadas por picos breves o ruido térmico.
- **Mecanismo:**
  - Aplica un promedio móvil ponderado exponencialmente sobre la ventana $hist\_n$.
  - Implementa histéresis con disparador Schmitt:
    - Transición a **INESTABLE** cuando `smoothed_score` $\ge 0.35$.
    - Transición a **CONFLICTO** cuando `smoothed_score` $\ge 0.70$.
    - Retorno a **ESTABLE** solo si desciende por debajo de los umbrales de recuperación ($< 0.25$ / $< 0.55$).

### 4. Compresión Vectorial $L_3$
- **Propósito:** Reducir dramáticamente el consumo de tokens y la latencia antes de enviar telemetría a la API de LLMs cuando el sistema está en estado normal (**ESTABLE**).
- **Mecanismo:** Mapea datos dispersos en representaciones vectoriales densas, logrando reducciones del payload de hasta un 90%.

### 5. Controlador de Autosanación y Bucle Cerrado (*Closed-Loop Control*)
- **Propósito:** En lugar de cancelar ejecuciones ante fallas o inestabilidad, el bucle cerrado analiza la fricción y reconfigura parámetros operativos dinámicamente.
- **Estrategias de Reconfiguración:**
  - `THROTTLE`: Reduce frecuencia de ejecución.
  - `BATCH_REDUCE`: Disminuye el tamaño de lote de trabajo.
  - `OFFLOAD`: Deriva carga a nodos secundarios o fallback.
  - `PAUSE`: Pausa temporalmente ejecuciones de alto riesgo.
- **Ciclo de Control:** `Observe` $\rightarrow$ `Decide` $\rightarrow$ `Act` $\rightarrow$ `Measure Delta Friction`.

### 6. Auditoría y Guardrail Posterior (`text_observe`)
- **Propósito:** Guardrail sintáctico y semántico sobre las salidas generadas por los modelos para prevenir alucinaciones en cascada o propagación de ruido a sub-agentes.

---

## 4. Métricas Clave de Observabilidad

El sistema expone las siguientes métricas Prometheus (`/metrics`):

| Métrica | Tipo | Descripción |
|---------|------|-------------|
| `edge_observer_friction_score` | Histogram | Distribución del score de fricción medido por el kernel C |
| `edge_observer_smoothed_score` | Gauge | Score suavizado por la membrana AOM |
| `edge_observer_regime` | Gauge | Régimen actual (0: ESTABLE, 1: INESTABLE, 2: CONFLICTO) |
| `edge_observer_regime_transitions_total` | Counter | Total de conmutaciones de régimen |
| `edge_observer_plans_total` | Counter | Planes de reconfiguración aplicados (por estrategia) |
| `edge_observer_delta_friction` | Histogram | Medición de impacto: cambio en fricción post-actuación |
| `edge_observer_sensor_latency_seconds` | Histogram | Latencia de ejecución del sensor SWAR |

