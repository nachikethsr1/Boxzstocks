"""Read/control HTTP API over MarketDataService (dashboard backend).

Stdlib-only ThreadingHTTPServer. Routes (all JSON):

  GET  /api/health
  GET  /api/snapshot?symbol=&timeframe=1m
  GET  /api/candles?symbol=ACME&timeframe=1m&limit=500
  GET  /api/range?symbol=ACME&timeframe=1m&start_ts=&end_ts=
  GET  /api/indicators?symbol=ACME&timeframe=1m&names=SMA10,RSI14&at_ts=
  GET  /api/quality?symbol=&timeframe=1m
  GET  /api/replay/status
  GET  /api/replay/candles        (emitted-so-far prefix of the replay session)
  POST /api/replay/control        {"action": "play|pause|reset|speed|step|seek|advance|configure",
                                   "value": ..., "symbol": ..., "timeframe": ...}

A ticker thread advances playing replay sessions using elapsed wall time;
emission order/content remain deterministic (see data/replay.py).
The MCP server reads the same SQLite database + replay sidecar, so the
dashboard and AI agents always see identical data.
"""

from __future__ import annotations

import argparse
import json
import threading
import time
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from urllib.parse import parse_qs, urlparse

from data.service import DEFAULT_TIMEFRAME, MarketDataService


def _int_param(query: dict, name: str) -> int | None:
    values = query.get(name)
    if not values:
        return None
    return int(values[0])


def make_handler(service: MarketDataService):
    class Handler(BaseHTTPRequestHandler):
        protocol_version = "HTTP/1.1"

        def log_message(self, fmt, *args):  # keep test/server logs quiet
            pass

        def _send_json(self, payload: dict, status: int = 200) -> None:
            body = json.dumps(payload).encode("utf-8")
            self.send_response(status)
            self.send_header("Content-Type", "application/json")
            self.send_header("Content-Length", str(len(body)))
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.end_headers()
            self.wfile.write(body)

        def do_OPTIONS(self):
            self.send_response(204)
            self.send_header("Access-Control-Allow-Origin", "*")
            self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
            self.send_header("Access-Control-Allow-Headers", "Content-Type")
            self.send_header("Content-Length", "0")
            self.end_headers()

        def do_GET(self):
            parsed = urlparse(self.path)
            query = parse_qs(parsed.query)
            path = parsed.path.rstrip("/") or "/"
            try:
                if path == "/api/health":
                    self._send_json({
                        "status": "ok",
                        "db_path": service.db_path,
                        "symbols": service.store.symbols(),
                        "replay": service.replay_status(),
                    })
                elif path == "/api/snapshot":
                    self._send_json(service.snapshot(
                        symbol=query.get("symbol", [None])[0],
                        timeframe=query.get("timeframe", [DEFAULT_TIMEFRAME])[0],
                    ))
                elif path == "/api/candles":
                    symbol = query.get("symbol", [None])[0]
                    if not symbol:
                        raise ValueError("symbol query parameter is required")
                    self._send_json(service.candles(
                        symbol=symbol,
                        timeframe=query.get("timeframe", [DEFAULT_TIMEFRAME])[0],
                        limit=_int_param(query, "limit") or 500,
                        start_ts=_int_param(query, "start_ts"),
                        end_ts=_int_param(query, "end_ts"),
                    ))
                elif path == "/api/range":
                    symbol = query.get("symbol", [None])[0]
                    start_ts = _int_param(query, "start_ts")
                    end_ts = _int_param(query, "end_ts")
                    if not symbol or start_ts is None or end_ts is None:
                        raise ValueError("symbol, start_ts and end_ts query parameters are required")
                    self._send_json(service.historical_range(
                        symbol=symbol,
                        timeframe=query.get("timeframe", [DEFAULT_TIMEFRAME])[0],
                        start_ts=start_ts, end_ts=end_ts,
                    ))
                elif path == "/api/indicators":
                    symbol = query.get("symbol", [None])[0]
                    if not symbol:
                        raise ValueError("symbol query parameter is required")
                    names_raw = query.get("names", [None])[0]
                    names = [n.strip() for n in names_raw.split(",")] if names_raw else None
                    self._send_json(service.indicator_values(
                        symbol=symbol,
                        timeframe=query.get("timeframe", [DEFAULT_TIMEFRAME])[0],
                        names=names,
                        at_ts=_int_param(query, "at_ts"),
                    ))
                elif path == "/api/quality":
                    self._send_json(service.quality_report(
                        symbol=query.get("symbol", [None])[0],
                        timeframe=query.get("timeframe", [DEFAULT_TIMEFRAME])[0],
                    ))
                elif path == "/api/replay/status":
                    self._send_json(service.replay_status())
                elif path == "/api/replay/candles":
                    session = service.replay_session
                    if session is None:
                        raise ValueError("no replay session configured; configure one first")
                    self._send_json({
                        "status": session.status(),
                        "items": session.visible(),
                    })
                else:
                    self._send_json({"error": f"unknown route {path}"}, status=404)
            except ValueError as exc:
                self._send_json({"error": str(exc)}, status=400)
            except FileNotFoundError as exc:
                self._send_json({"error": str(exc)}, status=503)
            except Exception as exc:  # noqa: BLE001 - surface as structured JSON
                self._send_json({"error": f"internal error: {exc}"}, status=500)

        def do_POST(self):
            parsed = urlparse(self.path)
            path = parsed.path.rstrip("/") or "/"
            try:
                length = int(self.headers.get("Content-Length") or 0)
                raw = self.rfile.read(length) if length else b"{}"
                payload = json.loads(raw.decode("utf-8") or "{}")
                if path == "/api/replay/control":
                    result = service.replay_control(
                        action=str(payload.get("action", "")),
                        value=payload.get("value"),
                        symbol=payload.get("symbol"),
                        timeframe=payload.get("timeframe"),
                    )
                    self._send_json({"ok": True, "status": result})
                else:
                    self._send_json({"error": f"unknown route {path}"}, status=404)
            except (ValueError, json.JSONDecodeError) as exc:
                self._send_json({"error": str(exc)}, status=400)
            except Exception as exc:  # noqa: BLE001
                self._send_json({"error": f"internal error: {exc}"}, status=500)

    return Handler


def make_server(service: MarketDataService, host: str, port: int) -> ThreadingHTTPServer:
    return ThreadingHTTPServer((host, port), make_handler(service))


def _ticker(service: MarketDataService, stop: threading.Event, interval: float = 0.1) -> None:
    last = time.monotonic()
    while not stop.is_set():
        stop.wait(interval)
        now = time.monotonic()
        service.replay_advance(now - last)
        last = now


def main() -> int:
    parser = argparse.ArgumentParser(description="STOCKMIND market-data REST API")
    parser.add_argument("--db", default="data/store/market.db")
    parser.add_argument("--host", default="0.0.0.0")
    parser.add_argument("--port", type=int, default=8787)
    args = parser.parse_args()

    service = MarketDataService(args.db)
    server = make_server(service, args.host, args.port)
    stop = threading.Event()
    ticker = threading.Thread(target=_ticker, args=(service, stop), daemon=True)
    ticker.start()
    print(f"market-data API on http://{args.host}:{args.port} (db={args.db})", flush=True)
    try:
        server.serve_forever()
    except KeyboardInterrupt:
        pass
    finally:
        stop.set()
        server.shutdown()
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
