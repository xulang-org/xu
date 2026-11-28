# XU-ZERO — Pocket Cyber-Tool OS on ESP32-C3

**XU-ZERO** is a standalone Flipper Zero-inspired handheld cyber-utility OS written in **Xu** (`xu/`) paired with an **ESP-IDF v5.3.2 C HAL** (`main/`) for the connected FoloToy AI Passport hardware (`ESP32-C3 QFN32`, 8 MB Flash, no PSRAM).

---

## Hardware Pinout & Specifications

| Subsystem | Interface / Chip | Pins / Config |
| --- | --- | --- |
| MCU | ESP32-C3 (RV32IMC, 160 MHz) | 8 MB Flash, ~320 KiB SRAM |
| Display | ST7789P3 240×320 Portrait RGB565 | `SPI2` 80 MHz: `SCLK=8`, `MOSI=9`, `CS=1`, `DC=20`, `RST=-1`, `BL=21` (LEDC PWM) |
| Buttons | 3-Key Analog Ladder | `GPIO0` (`ADC1_CH0`): `UP <150mV`, `DOWN <447mV`, `OK <1900mV`, idle `~2850mV` |
| Audio & Mic | ES8311 Codec (`I2C 0x18`) | Shared `I2C0 (SDA=10, SCL=7)`, `I2S0 (MCLK=6, BCLK=5, WS=3, DOUT=2, DIN=4)` |
| Fuel Gauge | CW2017 (`I2C 0x63`) | Shared `I2C0 (SDA=10, SCL=7)` -> Voltage (mV) & SoC (%) |
| USB Console | Native USB Serial/JTAG | `GPIO18/19` (`115200` baud CLI + screenshot stream) |
| Storage | Custom 4 MB SPIFFS (`/storage`) | Offset `0x310000`, holds `badble/*.txt` DuckyScripts |

---

## Navigation Controls (Single-Button Ladder)

* **UP Short / DOWN Short**: Move selection / scroll / step frequencies
* **OK Short**: Open menu / confirm / run action / capture
* **OK Double**: Special action (BLE Beacon toggle, Tone Sweep, Clear DTMF dial)
* **OK Long (`>= 650ms`)**: Go back to previous menu or Desktop (stops active sniffers/tone/mic)

---

## 5 Core Applications

1. **Wi-Fi Analyzer (`2.4G`)**
   * **AP Scanner**: Active scan up to 24 APs, sorted by RSSI, scrollable list + AP detail card (BSSID, channel, encryption).
   * **CH 1–13 Spectrum**: Per-channel congestion bar chart weighted by AP count & peak RSSI.
   * **Packet Sniffer**: Promiscuous 802.11 frame monitor (`PPS`, Beacon / Probe / Data counters, live packet history sparkline, recent probed SSIDs, channel locking `AUTO` or `CH 1..13`).
   * **STA Status**: Link state, local IP, connected SSID, RSSI, device identity.

2. **BLE & BadBLE (`HID`)**
   * **BLE Scanner**: Active 8 s scan capturing RSSI, device name, BD address, and vendor tag (Apple, Google, Microsoft, Espressif, Sony).
   * **Signal Radar**: Live target signal strength bar for closest device.
   * **BadBLE DuckyScript**: Lists and executes payloads stored in `/storage/badble/*.txt` over BLE HID Keyboard (`0x1812`).
   * **Media Remote**: BLE HID Consumer Control (`Vol+`, `Vol-`, `Play/Pause`, `Next`).
   * **Custom Beacon**: Broadcasts custom BLE iBeacon/Name frames (e.g. `XU-ZERO-Beacon`).

3. **Acoustic Lab (`AUDIO`)**
   * **Mic dB & Scope**: Live 16 kHz ES8311 ADC waveform oscilloscope, dBFS readout, peak detector, VU meter.
   * **Tone Generator**: Stepped synthesis (`220` to `4000 Hz`) + `440–1320 Hz` test sweep.
   * **DTMF Dialer**: Interactive 4×4 keypad (`0–9, *, #, A–D`) dual-tone generator + dialed buffer.
   * **Morse Beacon**: Transmits `"SOS"`, `"XU ZERO"`, `"CQ CQ"`, `"73 OK"` with audio CW + high-contrast visual flash.

4. **Pocket Tools (`QR/NFC`)**
   * **QR Code Generator**: ISO/IEC 18004 Byte-mode ECC-L QR Versions 1..6 for Device Card URI, Wi-Fi `WIFI:` share payload, and `https://xulang.org`.
   * **Passive NTAG213 Tag**: Inspects NDEF URI record & TLV size (`<= 144 B`) encoding BLE name + BT MAC.
   * **HW TRNG PassGen**: Hardware RNG (`esp_random`) 16-char high-entropy password generator.
   * **Stopwatch**: Millisecond stopwatch with Start / Pause / Reset.

5. **Settings & Sys (`HAL`)**
   * Brightness slider (`10%–100%`), Audio Volume, Mute toggle, Auto-Sleep timeout, SPIFFS file browser & delete, Hardware diagnostics (`esp_free`, stack watermark, Xu bare heap live/peak/error, ES8311/CW2017 probe), and Reboot.

---

## BadBLE DuckyScript Syntax (`/storage/badble/*.txt`)

Supported commands inside `.txt` files:
* `REM <comment>` — comment line
* `DELAY <ms>` — pause execution
* `STRING <text>` / `STRINGLN <text>` — type ASCII text (+ Enter)
* `ENTER`, `TAB`, `ESC`, `SPACE` — single keys
* `GUI [key]` / `CTRL [key]` / `ALT [key]` — modifier + optional key (e.g., `GUI SPACE`, `CTRL c`, `GUI r`)

Upload scripts from host without reflashing:
```bash
/Users/dmy/.espressif/python_env/idf5.3_py3.14_env/bin/python scripts/xu_companion.py put my_payload.txt badble/custom.txt
```

---

## Build, Flash & Companion CLI

### Build & Flash
```bash
cd /Users/dmy/work/xulang-org/xu-1/examples/esp32/xu_flipper
./scripts/build.sh --flash --port /dev/cu.usbmodem21201
```
*(Optional provisioning flags: `--ssid <wifi>` `--password <pass>` `--hid-name <name>` `--nfc-url <url>`)*

### Host Companion Tool (`scripts/xu_companion.py`)
Note: Opens USB Serial/JTAG with `DTR=False, RTS=False` to prevent resetting the chip.
```bash
PY=/Users/dmy/.espressif/python_env/idf5.3_py3.14_env/bin/python
$PY scripts/xu_companion.py info
$PY scripts/xu_companion.py ls
$PY scripts/xu_companion.py key ok
$PY scripts/xu_companion.py screenshot --out /tmp/xu_screen.png
$PY scripts/xu_companion.py wifi scan && $PY scripts/xu_companion.py wifi aps
```

### Host Regression Tests
```bash
/Users/dmy/.espressif/python_env/idf5.3_py3.14_env/bin/python scripts/test_xu_flipper_host.py
```
