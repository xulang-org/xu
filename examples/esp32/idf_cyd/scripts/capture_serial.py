#!/usr/bin/env python3
"""Capture the ESP32 serial console.

    scripts/capture_serial.py [PORT] [SECONDS]

Toggles DTR/RTS to reset the board first, then prints everything the
firmware logs. The reset pulse is what makes the capture start at the boot
banner instead of mid-run.
"""
import sys
import time

import serial

PORT = sys.argv[1] if len(sys.argv) > 1 else "/dev/cu.usbmodem21201"
SECONDS = int(sys.argv[2]) if len(sys.argv) > 2 else 25

ser = serial.Serial(PORT, 115200, timeout=0.2)
try:
    # esp32 convention: DTR low + RTS high pulls EN low, a reset pulse.
    ser.dtr = False
    ser.rts = True
    time.sleep(0.12)
    ser.rts = False
    time.sleep(0.4)
    end = time.time() + SECONDS
    while time.time() < end:
        data = ser.readline()
        if data:
            sys.stdout.write(data.decode("utf-8", "replace"))
            sys.stdout.flush()
finally:
    ser.close()
