#!/usr/bin/env bash
# Build, flash and report on the status panel for a given pinout.
#
#   scripts/lcd_try.sh --sclk 6 --mosi 7 --cs 10 --dc 4 [--rst 8] [--bl 5]
#
# A pin of "none" means the pin is not wired at all. The script reports what
# the panel did, so a wrong pinout is one command away from being found.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")/.." && pwd)"
PORT="${XU_PORT:-/dev/cu.usbmodem21201}"
MQTT_URI="${XU_MQTT_URI:-mqtt://10.0.0.19:1883}"
CAPTURE_SECONDS="${XU_CAPTURE_SECONDS:-25}"
LOG="/tmp/lcd_try.log"

ARGS=()
while [[ $# -gt 0 ]]; do
  case "$1" in
    --sclk) ARGS+=(--lcd-sclk "$2"); shift 2 ;;
    --mosi) ARGS+=(--lcd-mosi "$2"); shift 2 ;;
    --cs) ARGS+=(--lcd-cs "$2"); shift 2 ;;
    --dc) ARGS+=(--lcd-dc "$2"); shift 2 ;;
    --rst) ARGS+=(--lcd-rst "$2"); shift 2 ;;
    --bl) ARGS+=(--lcd-bl "$2"); shift 2 ;;
    --port) PORT="$2"; shift 2 ;;
    --mqtt-uri) MQTT_URI="$2"; shift 2 ;;
    --seconds) CAPTURE_SECONDS="$2"; shift 2 ;;
    -h|--help)
      echo "usage: scripts/lcd_try.sh --sclk N --mosi N --cs N --dc N [--rst N] [--bl N]"
      echo "       a pin of 'none' means the pin is not wired"
      exit 0
      ;;
    *) echo "unknown arg: $1" >&2; exit 2 ;;
  esac
done
if [[ ${#ARGS[@]} -eq 0 ]]; then
  echo "usage: scripts/lcd_try.sh --sclk N --mosi N --cs N --dc N [--rst N] [--bl N]" >&2
  exit 2
fi

# shellcheck disable=SC1091
source /tmp/idfenv.sh

"$ROOT/scripts/build.sh" --target esp32c3 --mqtt-uri "$MQTT_URI" --lcd-on "${ARGS[@]}"
idf.py -p "$PORT" flash

sleep 12
python3 "$ROOT/scripts/capture_serial.py" "$PORT" "$CAPTURE_SECONDS" > "$LOG" 2>&1 || true

echo
echo "=== panel outcome ==="
sed 's/\x1b\[[0-9;]*m//g' "$LOG" | grep -E "status_lcd|panel|Guru|rst:0x[89ac]" | head -12 || true

VERDICT="$(sed 's/\x1b\[[0-9;]*m//g' "$LOG" | grep -cE 'panel on; Xu draws the dashboard' || true)"
SKIPPED="$(sed 's/\x1b\[[0-9;]*m//g' "$LOG" | grep -cE 'panel skipped' || true)"
TIMEOUT="$(sed 's/\x1b\[[0-9;]*m//g' "$LOG" | grep -cE 'flush timed out' || true)"
echo
if [[ "$VERDICT" -gt 0 ]]; then
  echo "VERDICT: panel came up."
elif [[ "$SKIPPED" -gt 0 ]]; then
  echo "VERDICT: panel skipped — a pin lands on a reserved C3 GPIO (flash/USB/console)."
elif [[ "$TIMEOUT" -gt 0 ]]; then
  echo "VERDICT: panel found but never completed a transfer — wrong SCLK/MOSI/CS/DC."
else
  echo "VERDICT: no panel line in the log — check the flash and the wiring."
fi
