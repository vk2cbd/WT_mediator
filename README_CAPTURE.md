# Capturing WinTrak Serial Traffic

This is a practical way to reverse engineer the dialogue between Linux WinTrak
and the Arduino controller.

## Is this sensible?

Yes, but WinTrak should not open the real Arduino serial port directly while the
Python logger also tries to open it. Instead, run `wintrak_serial_proxy.py`.

The proxy creates a fake serial port for WinTrak, forwards all traffic to the
real Arduino, and logs both directions.

```text
WinTrak -> fake serial port -> Python proxy/logger -> real Arduino -> SVH3 drives
```

## Raspberry Pi Setup

Install Python serial support:

```bash
sudo apt update
sudo apt install -y python3-serial
```

Find the Arduino serial device:

```bash
ls -l /dev/ttyACM* /dev/ttyUSB*
```

If needed, give your user serial-port access and then log out/in:

```bash
sudo usermod -a -G dialout "$USER"
```

## Run the Proxy

Start with the most common runtime baud rates. The firmware upload baud from
the README is 115200, but that does not prove the runtime protocol baud.

Try 9600 first:

```bash
python3 wintrak_serial_proxy.py --real /dev/ttyACM0 --baud 9600
```

If WinTrak does not connect properly, stop the proxy and try:

```bash
python3 wintrak_serial_proxy.py --real /dev/ttyACM0 --baud 19200
python3 wintrak_serial_proxy.py --real /dev/ttyACM0 --baud 38400
python3 wintrak_serial_proxy.py --real /dev/ttyACM0 --baud 57600
python3 wintrak_serial_proxy.py --real /dev/ttyACM0 --baud 115200
```

The proxy prints a fake serial port such as:

```text
/tmp/wintrak-proxy
```

Configure WinTrak to use that port instead of `/dev/ttyACM0`.

If WinTrak refuses `/tmp/wintrak-proxy`, use the actual `/dev/pts/N` path printed
by the proxy.

## Capture Method

Make one recording per behaviour where possible. Keep notes with exact times.

Suggested capture sequence:

1. Start proxy.
2. Open WinTrak and connect to `/tmp/wintrak-proxy`.
3. Wait 10 seconds.
4. Press only one control, for example "stop".
5. Wait 5 seconds.
6. Stop proxy with `Ctrl+C`.
7. Rename or annotate the log with the action tested.

Useful actions to capture separately:

- Startup/connect only.
- Stop.
- Azimuth slew clockwise.
- Azimuth slew counter-clockwise.
- Elevation slew up.
- Elevation slew down.
- Small target move, for example azimuth +1 degree.
- Small elevation target move, for example elevation +1 degree.
- Tracking start.
- Tracking stop.
- Park/stow, if available.

## Log Format

Each line contains:

```text
wall_time, elapsed_seconds, direction, byte_count, hex, ascii
```

Example:

```text
2026-06-17 14:03:11.123, 2.532410, WINTRAK_TO_ARDUINO, 3, 57 54 0D, "WT<CR>"
```

Send the capture logs and the action notes back for analysis.

## Safety

During early capture, keep the antenna in a safe position and use low-risk
commands first. Have a physical stop/power-off method available in case WinTrak
or the proxy exposes an existing control problem.
