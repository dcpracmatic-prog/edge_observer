"""
Minimal HTTP metrics endpoint (stdlib only).

Exposes:
  GET /metrics   → Prometheus text format
  GET /health    → {"status": "ok"}
  GET /snapshot  → JSON snapshot of in-memory metrics

Usage:
  python -m src.metrics_server [--port 9100]
"""

from __future__ import annotations
import argparse
import json
from http.server import HTTPServer, BaseHTTPRequestHandler

from src.metrics import default_metrics


class MetricsHandler(BaseHTTPRequestHandler):
    def log_message(self, format, *args):  # quieter
        pass

    def do_GET(self):
        if self.path in ("/metrics", "/metrics/"):
            body = default_metrics.export_prometheus()
            self.send_response(200)
            self.send_header("Content-Type", default_metrics.content_type())
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path in ("/health", "/health/"):
            body = b'{"status":"ok"}'
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        elif self.path in ("/snapshot", "/snapshot/"):
            body = json.dumps(default_metrics.snapshot(), indent=2).encode()
            self.send_response(200)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)
        else:
            self.send_response(404)
            self.end_headers()


def main():
    parser = argparse.ArgumentParser(description="Edge Observer metrics server")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=9100)
    args = parser.parse_args()

    server = HTTPServer((args.host, args.port), MetricsHandler)
    print(f"Metrics server listening on http://{args.host}:{args.port}")
    print("  GET /metrics   — Prometheus exposition")
    print("  GET /health    — liveness")
    print("  GET /snapshot  — JSON snapshot")
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        print("\nShutting down.")
        server.server_close()


if __name__ == "__main__":
    main()
