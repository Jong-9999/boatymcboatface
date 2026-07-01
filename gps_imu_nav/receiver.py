#!/usr/bin/env python3
"""
Raspberry Pi receiver for the Arduino Uno (GPS + BNO055) sketch.

The Arduino is connected to the Pi over USB and emits one compact CSV line
per report at 115200 baud, newline-terminated, no labels:

    mx,my,mz,heading,roll,pitch,fix,lat,lon,alt,sats,hdop

Field meanings:
    mx,my,mz  magnetometer, microtesla
    heading   magnetic heading, deg from North (0..360)
    roll      rotation about Y axis, deg
    pitch     rotation about X axis, deg
    fix       GPS fix flag: 1 = valid location, 0 = no fix yet
    lat,lon   degrees (0 until fix)
    alt       altitude, meters (0 until fix)
    sats      satellites in use
    hdop      horizontal dilution of precision (99.99 = no fix)

Usage:
    python3 receiver.py                 # auto-detect port
    python3 receiver.py --port /dev/ttyACM0
    python3 receiver.py --csv log.csv   # also append parsed rows to a file

Requires: pip install pyserial
"""

import argparse
import csv
import glob
import sys
import time

import serial  # pyserial

# Field order must match the Arduino sketch exactly.
FIELDS = ["mx", "my", "mz", "heading", "roll", "pitch",
          "fix", "lat", "lon", "alt", "sats", "hdop"]

# Per-field parsers so we get proper types (ints for fix/sats, float rest).
CASTS = {
    "fix": int,
    "sats": int,
}


def autodetect_port():
    """Return the first likely Arduino serial device, or None."""
    # ttyACM* = native USB (Uno R3 clones with ATmega16U2, or R4);
    # ttyUSB* = CH340/FTDI USB-serial adapters.
    candidates = sorted(glob.glob("/dev/ttyACM*")) + sorted(glob.glob("/dev/ttyUSB*"))
    return candidates[0] if candidates else None


def parse_line(line):
    """Parse one CSV line into a dict, or return None if it doesn't match."""
    parts = line.strip().split(",")
    if len(parts) != len(FIELDS):
        return None  # startup banners / partial lines / noise -> skip
    row = {}
    try:
        for name, value in zip(FIELDS, parts):
            row[name] = CASTS.get(name, float)(value)
    except ValueError:
        return None  # non-numeric token -> not a data line
    return row


def format_row(row):
    """Human-readable one-liner for the console."""
    base = (f"mag[uT] ({row['mx']:+.2f},{row['my']:+.2f},{row['mz']:+.2f})  "
            f"hdg {row['heading']:5.1f}  "
            f"roll {row['roll']:+6.1f}  pitch {row['pitch']:+6.1f}  ")
    if row["fix"]:
        gps = (f"GPS {row['lat']:.6f},{row['lon']:.6f} "
               f"alt {row['alt']:.1f}m  sats {row['sats']}  hdop {row['hdop']:.2f}")
    else:
        gps = f"GPS no-fix  sats {row['sats']}  hdop {row['hdop']:.2f}"
    return base + gps


def main():
    ap = argparse.ArgumentParser(description="Receive Arduino GPS+IMU CSV over USB UART.")
    ap.add_argument("--port", help="Serial device (default: auto-detect ttyACM*/ttyUSB*)")
    ap.add_argument("--baud", type=int, default=115200, help="Baud rate (default 115200)")
    ap.add_argument("--csv", help="Optional path to append parsed rows as CSV")
    args = ap.parse_args()

    port = args.port or autodetect_port()
    if not port:
        sys.exit("No serial port found. Plug in the Arduino or pass --port.")

    # Optional CSV logger with a header row.
    csv_file = None
    csv_writer = None
    if args.csv:
        csv_file = open(args.csv, "a", newline="")
        csv_writer = csv.DictWriter(csv_file, fieldnames=["t_unix"] + FIELDS)
        if csv_file.tell() == 0:
            csv_writer.writeheader()

    print(f"Listening on {port} @ {args.baud} baud. Ctrl-C to stop.")

    # Retry loop so an unplug/replug doesn't kill the program.
    while True:
        try:
            with serial.Serial(port, args.baud, timeout=1) as ser:
                while True:
                    raw = ser.readline().decode("ascii", errors="replace")
                    if not raw:
                        continue  # timeout, no data this cycle
                    row = parse_line(raw)
                    if row is None:
                        continue  # skip banners / malformed lines silently
                    print(format_row(row))
                    if csv_writer:
                        csv_writer.writerow({"t_unix": round(time.time(), 3), **row})
                        csv_file.flush()
        except serial.SerialException as e:
            print(f"Serial error: {e}. Reconnecting in 2s...", file=sys.stderr)
            time.sleep(2)
            # Re-detect in case the device node changed (e.g. ACM0 -> ACM1).
            if not args.port:
                port = autodetect_port() or port
        except KeyboardInterrupt:
            print("\nStopped.")
            break

    if csv_file:
        csv_file.close()


if __name__ == "__main__":
    main()
