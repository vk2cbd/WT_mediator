#!/usr/bin/env python3
"""
Serial proxy/logger for reverse engineering WinTrak <-> Arduino traffic.

Run this on the Raspberry Pi, point it at the real Arduino serial device, then
configure WinTrak to use the pseudo-terminal printed by this program.

Example:
    python3 wintrak_serial_proxy.py --real /dev/ttyACM0 --baud 9600

If the baud rate is unknown, try the rates suggested in README_CAPTURE.md.
"""

from __future__ import annotations

import argparse
import os
import pty
import select
import signal
import sys
import termios
import time
from dataclasses import dataclass
from pathlib import Path

try:
    import serial
except ImportError:
    print("Missing dependency: pyserial. Install with: python3 -m pip install pyserial", file=sys.stderr)
    raise


CONTROL_NAMES = {
    0x00: "NUL",
    0x01: "SOH",
    0x02: "STX",
    0x03: "ETX",
    0x04: "EOT",
    0x05: "ENQ",
    0x06: "ACK",
    0x07: "BEL",
    0x08: "BS",
    0x09: "TAB",
    0x0A: "LF",
    0x0B: "VT",
    0x0C: "FF",
    0x0D: "CR",
    0x0E: "SO",
    0x0F: "SI",
    0x10: "DLE",
    0x11: "DC1",
    0x12: "DC2",
    0x13: "DC3",
    0x14: "DC4",
    0x15: "NAK",
    0x16: "SYN",
    0x17: "ETB",
    0x18: "CAN",
    0x19: "EM",
    0x1A: "SUB",
    0x1B: "ESC",
    0x1C: "FS",
    0x1D: "GS",
    0x1E: "RS",
    0x1F: "US",
    0x7F: "DEL",
}


@dataclass
class LogWriter:
    path: Path
    start_monotonic: float
    start_wall: float

    def __post_init__(self) -> None:
        self.path.parent.mkdir(parents=True, exist_ok=True)
        self.file = self.path.open("a", encoding="utf-8", buffering=1)
        self.file.write(f"# WinTrak serial capture started {time.strftime('%Y-%m-%d %H:%M:%S %z')}\n")
        self.file.write("# Columns: wall_time, elapsed_seconds, direction, byte_count, hex, ascii\n")

    def close(self) -> None:
        self.file.close()

    def write(self, direction: str, data: bytes) -> None:
        now = time.time()
        elapsed = time.monotonic() - self.start_monotonic
        wall = time.strftime("%Y-%m-%d %H:%M:%S", time.localtime(now))
        millis = int((now - int(now)) * 1000)
        hex_text = data.hex(" ").upper()
        ascii_text = render_ascii(data)
        self.file.write(f"{wall}.{millis:03d}, {elapsed:0.6f}, {direction}, {len(data)}, {hex_text}, {ascii_text}\n")


def render_ascii(data: bytes) -> str:
    parts: list[str] = []
    for byte in data:
        if 32 <= byte <= 126:
            ch = chr(byte)
            if ch in {"\\", '"'}:
                parts.append("\\" + ch)
            else:
                parts.append(ch)
        elif byte in CONTROL_NAMES:
            parts.append(f"<{CONTROL_NAMES[byte]}>")
        else:
            parts.append(f"<0x{byte:02X}>")
    return '"' + "".join(parts) + '"'


def set_raw(fd: int) -> None:
    attrs = termios.tcgetattr(fd)
    attrs[0] = 0
    attrs[1] = 0
    attrs[2] = attrs[2] | termios.CS8 | termios.CLOCAL | termios.CREAD
    attrs[3] = 0
    attrs[6][termios.VMIN] = 1
    attrs[6][termios.VTIME] = 0
    termios.tcsetattr(fd, termios.TCSANOW, attrs)


def parse_args() -> argparse.Namespace:
    parser = argparse.ArgumentParser(
        description="Create a pseudo-serial port for WinTrak and log traffic to/from the real Arduino."
    )
    parser.add_argument("--real", required=True, help="Real Arduino serial device, for example /dev/ttyACM0")
    parser.add_argument("--baud", type=int, default=9600, help="Runtime serial baud rate. Default: 9600")
    parser.add_argument("--log", default=None, help="Capture log path. Default: captures/wintrak-YYYYmmdd-HHMMSS.log")
    parser.add_argument("--symlink", default="/tmp/wintrak-proxy", help="Stable symlink pointing to pseudo-terminal")
    parser.add_argument("--timeout", type=float, default=0.05, help="Read timeout in seconds")
    parser.add_argument("--rtscts", action="store_true", help="Enable RTS/CTS hardware flow control")
    parser.add_argument("--xonxoff", action="store_true", help="Enable XON/XOFF software flow control")
    return parser.parse_args()


def main() -> int:
    args = parse_args()
    timestamp = time.strftime("%Y%m%d-%H%M%S")
    log_path = Path(args.log) if args.log else Path("captures") / f"wintrak-{timestamp}.log"

    print(f"Opening real Arduino port {args.real} at {args.baud} baud...")
    real = serial.Serial(
        port=args.real,
        baudrate=args.baud,
        bytesize=serial.EIGHTBITS,
        parity=serial.PARITY_NONE,
        stopbits=serial.STOPBITS_ONE,
        timeout=0,
        write_timeout=1,
        rtscts=args.rtscts,
        xonxoff=args.xonxoff,
    )

    master_fd, slave_fd = pty.openpty()
    set_raw(master_fd)
    set_raw(slave_fd)
    slave_name = os.ttyname(slave_fd)

    if args.symlink:
        try:
            symlink = Path(args.symlink)
            if symlink.exists() or symlink.is_symlink():
                symlink.unlink()
            symlink.symlink_to(slave_name)
            display_name = str(symlink)
        except OSError as exc:
            print(f"Could not create symlink {args.symlink}: {exc}", file=sys.stderr)
            display_name = slave_name
    else:
        display_name = slave_name

    logger = LogWriter(log_path, start_monotonic=time.monotonic(), start_wall=time.time())
    stopping = False

    def stop(_signum: int, _frame: object) -> None:
        nonlocal stopping
        stopping = True

    signal.signal(signal.SIGINT, stop)
    signal.signal(signal.SIGTERM, stop)

    print()
    print("Proxy ready.")
    print(f"  Configure WinTrak serial port as: {display_name}")
    print(f"  Real Arduino port:              {args.real}")
    print(f"  Baud:                           {args.baud}")
    print(f"  Log file:                       {log_path.resolve()}")
    print()
    print("Leave this running while you operate WinTrak. Press Ctrl+C when finished.")

    try:
        while not stopping:
            readable, _, _ = select.select([master_fd, real.fileno()], [], [], args.timeout)

            if master_fd in readable:
                data = os.read(master_fd, 4096)
                if data:
                    real.write(data)
                    logger.write("WINTRAK_TO_ARDUINO", data)

            if real.fileno() in readable:
                data = real.read(4096)
                if data:
                    os.write(master_fd, data)
                    logger.write("ARDUINO_TO_WINTRAK", data)

    finally:
        print("\nStopping proxy...")
        logger.close()
        real.close()
        os.close(master_fd)
        os.close(slave_fd)
        if args.symlink:
            try:
                symlink = Path(args.symlink)
                if symlink.is_symlink():
                    symlink.unlink()
            except OSError:
                pass

    print(f"Capture saved to {log_path.resolve()}")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
