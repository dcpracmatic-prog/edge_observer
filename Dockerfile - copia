# Edge Observer — multi-stage image (generic, no cloud vendor lock-in)
# Build:  docker build -t edge-observer:latest .
# Run:    docker run --rm -p 9100:9100 edge-observer:latest

# ----- build C kernel -----
FROM python:3.11-slim AS builder
RUN apt-get update && apt-get install -y --no-install-recommends \
    gcc build-essential \
    && rm -rf /var/lib/apt/lists/*
WORKDIR /build
COPY core/swar_fleet.c core/
RUN gcc -O3 -fPIC -shared core/swar_fleet.c -o core/libswar_fleet.so
COPY requirements.txt .
RUN pip install --no-cache-dir --prefix=/install -r requirements.txt

# ----- runtime -----
FROM python:3.11-slim
WORKDIR /app

ENV PYTHONUNBUFFERED=1 \
    PYTHONDONTWRITEBYTECODE=1 \
    PYTHONPATH=/app \
    PORT=8080

COPY --from=builder /build/core/libswar_fleet.so core/
COPY --from=builder /install /usr/local
COPY core/swar_fleet.c core/
COPY src/ src/
COPY validation/ validation/
COPY prometheus/ prometheus/
COPY grafana/ grafana/
COPY docs/ docs/
COPY Makefile requirements.txt README.md ./

EXPOSE 8080

# Default entrypoint for Cloud Run (uses PORT env var defaulting to 8080)
CMD ["python", "-m", "src.server"]
