#!/usr/bin/env bash
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/.." && pwd)"
cd "$ROOT"

echo "=== 1. Compile SWAR C kernel ==="
make build

echo ""
echo "=== 2. Friction discrimination validation ==="
make validate

echo ""
echo "=== 3. Closed-loop demo ==="
make demo

echo ""
echo "Done."
