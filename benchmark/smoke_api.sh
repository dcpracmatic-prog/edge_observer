#!/usr/bin/env bash
set -euo pipefail
PORT="${PORT:-18080}"
PYTHONPATH=. python api/server.py >/tmp/edge-observer-api.log 2>&1 &
PID=$!
trap 'kill "$PID" 2>/dev/null || true' EXIT
sleep 1
curl -fsS "http://127.0.0.1:${PORT}/health"
printf '\n'
curl -fsS -X POST "http://127.0.0.1:${PORT}/observe" \
  -H 'Content-Type: application/json' \
  -d '{"agent_id":"smoke","task_name":"smoke_test","status_mask":1311768467463790320,"payload_hash":1311768467463790320,"raw_logs":"OK","latency_ms":10,"error_count":0}' \
  | python -m json.tool
