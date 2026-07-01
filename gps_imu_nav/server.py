#!/usr/bin/env python3
"""
Serial -> WebSocket bridge + dashboard server, to run on the Raspberry Pi.

Reads the Arduino's CSV lines from the USB serial port, and:
  * serves a live dashboard at   http://<pi-ip>:8000/
  * broadcasts each reading as JSON over a WebSocket at  ws://<pi-ip>:8000/ws

Open the dashboard from any computer on the same network.

Usage:
    python3 server.py                      # auto-detect port, listen on 0.0.0.0:8000
    python3 server.py --port /dev/ttyUSB0
    python3 server.py --http-port 8080

Requires: pip install pyserial aiohttp
"""

import argparse
import asyncio
import csv
import os
import time

import serial  # pyserial
from aiohttp import web, WSMsgType

# Reuse the parsing already written for the plain receiver.
from receiver import FIELDS, parse_line, autodetect_port

HERE = os.path.dirname(os.path.abspath(__file__))

# Connected browser WebSocket clients, and the most recent reading (so a
# newly-opened page shows data immediately instead of a blank screen).
clients = set()
latest = None


async def broadcast(row):
    """Send a reading to every connected client; drop any that have gone away."""
    global latest
    latest = row
    dead = []
    for ws in clients:
        try:
            await ws.send_json(row)
        except ConnectionResetError:
            dead.append(ws)
    for ws in dead:
        clients.discard(ws)


def serial_loop(port, baud, loop, csv_path=None):
    """Blocking serial reader; runs in a background thread.

    Parsed rows are handed to the asyncio event loop via run_coroutine_threadsafe
    so the broadcast happens on the loop thread where the sockets live. If a CSV
    path is given, each row is also appended to it (writing happens here, off the
    event loop, so file I/O never stalls the sockets).
    """
    writer = None
    csv_file = None
    if csv_path:
        csv_file = open(csv_path, "a", newline="")
        writer = csv.DictWriter(csv_file, fieldnames=["t"] + FIELDS)
        if csv_file.tell() == 0:
            writer.writeheader()

    while True:
        try:
            with serial.Serial(port, baud, timeout=1) as ser:
                print(f"[serial] open {port} @ {baud}")
                while True:
                    raw = ser.readline().decode("ascii", errors="replace")
                    if not raw:
                        continue
                    row = parse_line(raw)
                    if row is None:
                        continue  # startup banners / noise
                    row["t"] = round(time.time(), 3)
                    if writer:
                        writer.writerow(row)
                        csv_file.flush()
                    asyncio.run_coroutine_threadsafe(broadcast(row), loop)
        except serial.SerialException as e:
            print(f"[serial] error: {e}; retrying in 2s")
            time.sleep(2)


async def ws_handler(request):
    """One browser connection. We only push; we don't expect messages back."""
    ws = web.WebSocketResponse(heartbeat=20)
    await ws.prepare(request)
    clients.add(ws)
    if latest is not None:
        await ws.send_json(latest)
    try:
        async for msg in ws:
            if msg.type == WSMsgType.ERROR:
                break
    finally:
        clients.discard(ws)
    return ws


async def index(request):
    return web.FileResponse(os.path.join(HERE, "index.html"))


async def on_startup(app):
    # Launch the serial reader thread, bound to this event loop.
    loop = asyncio.get_event_loop()
    import threading
    t = threading.Thread(
        target=serial_loop,
        args=(app["port"], app["baud"], loop, app["csv"]),
        daemon=True,
    )
    t.start()


def main():
    ap = argparse.ArgumentParser(description="Serial->WebSocket dashboard server.")
    ap.add_argument("--port", help="Serial device (default: auto-detect)")
    ap.add_argument("--baud", type=int, default=115200)
    ap.add_argument("--host", default="0.0.0.0", help="HTTP bind address")
    ap.add_argument("--http-port", type=int, default=8000)
    ap.add_argument("--csv", help="Optional path to append readings as CSV")
    args = ap.parse_args()

    port = args.port or autodetect_port()
    if not port:
        raise SystemExit("No serial port found. Plug in the Arduino or pass --port.")

    app = web.Application()
    app["port"] = port
    app["baud"] = args.baud
    app["csv"] = args.csv
    app.on_startup.append(on_startup)
    app.add_routes([
        web.get("/", index),
        web.get("/ws", ws_handler),
    ])

    print(f"Dashboard:  http://<this-pi-ip>:{args.http_port}/")
    print(f"WebSocket:  ws://<this-pi-ip>:{args.http_port}/ws")
    web.run_app(app, host=args.host, port=args.http_port)


if __name__ == "__main__":
    main()
