#!/usr/bin/env python3
# Copyright © 2026 Josue Ivan Sanchez. All rights reserved.
"""Fake services for guardian v1 tests — stdlib only.

Same ctl-file kill mechanism as the prototype: write "die" to --ctl and
the service exits cleanly, so a test can kill it deterministically
without hunting PIDs.

Modes:
  ollama  GET / -> 200 "Ollama is running"; GET /api/tags -> 200 models list
  webui   GET /health -> 200 {"status": true}; GET /ready -> 200 (503 if --not-ready)
  edge    GET /mcp -> 404 (alive: any non-5xx counts as alive through a tunnel);
          --fail-502 makes it answer 502 instead (dead chain)
  tcp     Accepts TCP connections on --port and closes them immediately.

Usage:
  python3 fake_service.py --mode ollama --port 18080 --ctl ollama.ctl
  python3 fake_service.py --mode webui  --port 18081 --ctl webui.ctl [--not-ready]
  python3 fake_service.py --mode edge   --port 18082 --ctl edge.ctl [--fail-502]
  python3 fake_service.py --mode tcp    --port 18083 --ctl tcp.ctl
"""

import argparse
import json
import os
import signal
import socket
import sys
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer


def make_handler(mode, not_ready=False, fail_502=False):
    class Handler(BaseHTTPRequestHandler):
        def do_GET(self):
            if mode == "ollama":
                if self.path == "/":
                    body = b"Ollama is running"
                    self._send(200, body, "text/plain")
                elif self.path == "/api/tags":
                    body = json.dumps({"models": [{"name": "llama3.1:8b"}]}).encode()
                    self._send(200, body, "application/json")
                else:
                    self._send(404, b"", "text/plain")
            elif mode == "webui":
                if self.path == "/health":
                    body = json.dumps({"status": True}).encode()
                    self._send(200, body, "application/json")
                elif self.path == "/ready":
                    if not_ready:
                        self._send(503, b"not ready", "text/plain")
                    else:
                        self._send(200, b"ready", "text/plain")
                else:
                    self._send(404, b"", "text/plain")
            elif mode == "edge":
                if fail_502:
                    self._send(502, b"Bad Gateway", "text/plain")
                else:
                    # 404 = the tunnel carried the request and the backend
                    # answered (any non-5xx counts as alive).
                    self._send(404, b"Not Found", "text/plain")
            else:
                self._send(404, b"", "text/plain")

        def _send(self, status, body, ctype):
            self.send_response(status)
            self.send_header("Content-Type", ctype)
            self.send_header("Content-Length", str(len(body)))
            self.end_headers()
            self.wfile.write(body)

        def log_message(self, *args):
            pass
    return Handler


def ctl_says_die(ctl_path):
    try:
        with open(ctl_path, "r", encoding="utf-8") as f:
            return f.read().strip() == "die"
    except OSError:
        return False


def watch_ctl(ctl_path, stop):
    while not stop.is_set():
        if ctl_says_die(ctl_path):
            print("ctl says die — exiting", flush=True)
            os._exit(0)
        time.sleep(0.3)


def serve_http(port, ctl_path, handler_cls):
    server = ThreadingHTTPServer(("127.0.0.1", port), handler_cls)
    stop = threading.Event()
    threading.Thread(target=watch_ctl, args=(ctl_path, stop), daemon=True).start()
    print("fake http service on 127.0.0.1:%d" % port, flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        server.server_close()


def serve_tcp(port, ctl_path):
    sock = socket.socket(socket.AF_INET, socket.SOCK_STREAM)
    sock.setsockopt(socket.SOL_SOCKET, socket.SO_REUSEADDR, 1)
    sock.bind(("127.0.0.1", port))
    sock.listen(5)
    sock.settimeout(0.5)
    stop = threading.Event()
    threading.Thread(target=watch_ctl, args=(ctl_path, stop), daemon=True).start()
    print("fake tcp service on 127.0.0.1:%d" % port, flush=True)
    try:
        while True:
            try:
                conn, _ = sock.accept()
                conn.close()
            except socket.timeout:
                continue
    except KeyboardInterrupt:
        pass
    finally:
        sock.close()


def main():
    parser = argparse.ArgumentParser(description="Fake service for guardian v1 tests")
    parser.add_argument(
        "--mode", choices=["ollama", "webui", "edge", "tcp"], required=True
    )
    parser.add_argument("--port", type=int, required=True)
    parser.add_argument(
        "--ctl", required=True, help="ctl file; write 'die' to stop the service"
    )
    parser.add_argument(
        "--not-ready", action="store_true", help="webui: /ready answers 503"
    )
    parser.add_argument(
        "--fail-502", action="store_true", help="edge: answer 502 (dead chain)"
    )
    args = parser.parse_args()
    signal.signal(signal.SIGTERM, lambda *_: sys.exit(0))
    if args.mode == "tcp":
        serve_tcp(args.port, args.ctl)
    else:
        handler = make_handler(
            args.mode, not_ready=args.not_ready, fail_502=args.fail_502
        )
        serve_http(args.port, args.ctl, handler)


if __name__ == "__main__":
    main()
