# Xu IDF CYD — official BT/Wi-Fi static libraries

Delivery firmware for phone control on ESP32-2432S028 (classic ESP32).
**Radio comes from ESP-IDF’s official static libraries** (`libbtdm*`, Wi-Fi,
coexist/PHY as pulled by the IDF build). The pure-Xu coexistence demo under
`examples/esp32/status_demo/` is experimental and is not this delivery path.

This port keeps the MQTT command envelope and **absolute** mouse reports
(`0..32767`) used by the Xu host agent, so taps do not accumulate relative
offset. The CYD LCD shows the `status_demo` dashboard: Xu draws it with
`status_demo/ui.xu` over `#embedded/display`, and C only pushes the pixels
through ESP-IDF `esp_lcd`.

## Xu application, C host

The MQTT client and command handling are Xu: `xu/app.xu` uses
`#embedded/mqtt` and `#embedded/bluetooth/control`. The build compiles it with
the repository's `bin/xu` (`make bin/xu` first) into an Xtensa relocatable
object (`--target xtensa-esp32-none --emit-obj -o xu_app.o`) that links into
the `main` component. CMake stages `xu/*.xu` (app, screen backend, compact
font) together with `status_demo/ui.xu` and compiles them as one program.

C keeps what the official libraries own: Wi-Fi, BLE HID (`hid_abs.c`), the
LCD panel driver (`status_lcd.c`: init, rectangle fill, pixel spans coalesced
into one SPI transfer per rectangle) and FreeRTOS. `main/xu_host.c` exposes
them to Xu as `c_call6("xu_host_*", ...)` services (TCP send/receive, HID
state/reports, Wi-Fi state, logging, LCD fill/write/flush), allocates the
64 KiB Xu heap before Wi-Fi/BT start, and runs the Xu loop in its own task
(started before Wi-Fi so the screen comes up first).

`c_call6` arguments are int words or borrowed buffers: `&s` / `$&s` for a
string passes its byte pointer, `&a` for a `[]int` passes a pointer to 8-byte
little-endian elements. Pass the length as a separate word (read it before
the borrow); the pointer is valid only for the duration of the call.

## Pin and install

```text
examples/esp32/idf_cyd/IDF_VERSION  →  v5.3.2
```

Install that ESP-IDF tag for ESP32, then:

```sh
. $IDF_PATH/export.sh
cd examples/esp32/idf_cyd
./scripts/build.sh --ssid 'YOUR_SSID' --password 'YOUR_PSK' \
  --mqtt-uri 'mqtt://BROKER_LAN_IPV4:1883'
idf.py -p /dev/cu.usbserial-2110 flash monitor
```

Credentials are sdkconfig values from the build script; do not commit them.
Use a WPA2-PSK 2.4 GHz LAN and an anonymous Mosquitto listener on the broker
LAN address (same profile as the Xu MQTT agent).

## ESP32-C3 (RISC-V) port

The same delivery firmware builds for the ESP32-C3, where the Xu application
is a **RISC-V** relocatable object instead of an Xtensa one. The chip
difference is handled in three places:

| where | ESP32 | ESP32-C3 |
| --- | --- | --- |
| Xu object | `--target xtensa-esp32-none` | `--target riscv32imac-none --allow-int64-pairs` |
| ELF object | `EM_XTENSA`, `R_XTENSA_32` literals | `EM_RISCV`, `R_RISCV_HI20` + `R_RISCV_LO12_I` pairs |
| C entry | Xtensa windowed `entry`/`callx` | plain C ABI: `a0-a5` args, `ra` kept in `s1` |

`main/CMakeLists.txt` picks the triple from `IDF_TARGET`, so the same source
tree builds both chips. `scripts/build.sh --target esp32c3` switches the
sdkconfig target and selects `sdkconfig.defaults.esp32c3` (8 MB flash).

```sh
. $IDF_PATH/export.sh
cd examples/esp32/idf_cyd
./scripts/build.sh --target esp32c3 --ssid 'YOUR_SSID' --password 'YOUR_PSK' \
  --mqtt-uri 'mqtt://BROKER_LAN_IPV4:1883'
idf.py -p /dev/cu.usbmodem21201 flash monitor
```

Notes:

- The panel runs over **SPI2_HOST** on both chips, but for different reasons.
  The C3 flash sits on its own SPI0 controller; what the C3 HAL does *not*
  have is `SPI1_HOST` — `SPI_LL_GET_HW` maps host 0 to `NULL` on this chip,
  so a driver on `SPI1_HOST` has no hardware and the boot task wedges. Only
  `SPI2_HOST` (GPSPI2) exists. The panel wiring lives in Kconfig
  (`XU_LCD_SPI_HOST`, `XU_LCD_SCLK`, `XU_LCD_MOSI`, `XU_LCD_CS`,
  `XU_LCD_DC`, `XU_LCD_RST`, `XU_LCD_BL`); the driver is the same for both
  chips.
- The C3 reserves GPIO 12..17 for the SPI0 flash and GPIO 18/19 for the USB
  pads. A panel wired to any of them breaks the flash — configuring GPIO 14
  (the flash chip select) as a plain output leaves the CPU fetching instructions
  from a flash that no longer sees its CS, and the board dies in a watchdog
  reset with no panic. `status_lcd.c` therefore refuses those pins and falls
  back to headless. The GPSPI2 fixed pins are CLK=6, MOSI=7, CS=10, MISO=2;
  DC, RST and BL can be any free GPIO.
- `XU_LCD_ENABLED` turns the panel off entirely for a headless build; the
  dashboard drawing code stays compiled either way. `XU_LCD_RST` and
  `XU_LCD_BL` take -1 for "not wired"; without a reset pin the driver waits
  120 ms for the panel's own power-on reset.
- `scripts/lcd_try.sh` builds, flashes and reports what the panel did for a
  given pinout, so a wrong wiring is one command away from being found:

  ```sh
  scripts/lcd_try.sh --sclk 6 --mosi 7 --cs 10 --dc 4 --rst 8 --bl 5
  ```

  It ends with a verdict: panel came up / a pin is on a reserved GPIO / the
  panel never completed a transfer.
- The C3 has no Bluetooth Classic controller. The firmware only uses BLE,
  and `esp_bt_controller_mem_release(ESP_BT_MODE_CLASSIC_BT)` is a no-op on
  that chip.
- Every 32-bit backend keeps `int` arithmetic in 32 bits, the Xtensa
  delivery path included. `--allow-int64-pairs` switches off the width
  diagnostic for sources that already fit that range, the same way the thumb
  target does it.

### FoloToy AI Passport panel

The C3 board is a **FoloToy AI Passport**: a 240x320 portrait ST7789P3 on
`SPI2_HOST`. Its panel pinout and the panel's own quirks come from the vendor
BSP (`components/bsp/include/bsp_pins.h` and `components/bsp/src/bsp_display.c`
in `FoloToy/ai-passport`), and `sdkconfig.defaults.esp32c3` carries them:

| signal | GPIO | note |
| --- | --- | --- |
| SCLK | 8 | SPI2_HOST |
| MOSI | 9 | SPI2_HOST, no MISO: the panel cannot be read back |
| CS | 1 | |
| DC | 20 | also the UART0 RX pin |
| RST | -1 | the panel has no reset line; the driver uses SWRESET |
| BL | 21 | LEDC PWM backlight, also the UART0 TX pin |

Because GPIO 20/21 are the UART0 pins, the console runs on the C3's native
**USB Serial/JTAG** (`CONFIG_ESP_CONSOLE_USB_SERIAL_JTAG`); the logs still
arrive on the same `/dev/cu.usbmodem*` port. `status_lcd.c` keeps GPIO 20/21
reserved as long as the console still sits on UART0, so a board that forgets
this switch fails loudly instead of flickering the backlight.

Panel specifics that the generic ST7789 driver does not cover, all wired
through Kconfig:

- `XU_LCD_WIDTH` / `XU_LCD_HEIGHT` — 240x320 portrait for the AI Passport,
  320x240 landscape for the CYD. The Xu side asks the driver for the size
  (`xu_host_lcd_width/height`), so the dashboard adapts instead of assuming a
  panel.
- `XU_LCD_MADCTL` — 0 (portrait) for the AI Passport, 0x70 (landscape) for the
  CYD. The driver writes 0x36 itself instead of using `esp_lcd_panel_mirror()`,
  because that call rewrites the register from the value it tracked and would
  drop the rotation bits.
- `XU_LCD_INVERT` — this panel ships with the colour polarity inverted, so it
  needs INVON (0x21).
- `XU_LCD_ST7789P3` — sends the panel factory porch/power/gamma registers.
  The stock esp_lcd driver only sends SLPOUT, COLMOD, RAMWR and MADCTL, and
  this panel stays dim and washed out without them.
- `XU_LCD_BL_PWM` — drives the backlight from LEDC (5 kHz, 10 bit) instead of
  a plain enable line.
- `XU_LCD_PCLK_HZ` — 80 MHz on the AI Passport, 40 MHz on the CYD.

The dashboard layout follows the panel: `status_demo/ui.xu` has a narrow
branch for panels under 300 px wide, where the value of a row sits on the same
line as its label and the section tags are dropped.

`scripts/render_preview.py` renders the dashboard off-device from the real
glyph tables in `xu/font.xu` and audits the layout (every glyph inside the
panel, no two rows overlapping):

```sh
python3 scripts/render_preview.py --out /tmp/dashboard.png --width 240 --height 320
python3 scripts/render_preview.py --out /tmp/dashboard.png --width 240 --height 320 --invert
```

`--invert` applies the INVON polarity, which is what the panel really shows.


### Passive NTAG213 NFC tag (FoloToy AI Passport)

The FoloToy AI Passport carries a passive **NTAG213** NFC tag (144 bytes of user
memory, pages `4..39`) under the back cover that is **not wired to the ESP32-C3
GPIOs**. The MCU therefore cannot write the tag electrically; instead:

- The firmware exposes each board's Bluetooth MAC (`bt_mac`), BLE HID name
  (`hid_name`), `node_id` and canonical `nfc_uri` on the serial boot banner and
  in the MQTT `/status` payload (`nfc_uri`).
- `--nfc-url URL` in `scripts/build.sh` (or `CONFIG_XU_NFC_URL`, or `"nfc_url"` in
  the Stage 1 `0xFF01` BLE provisioning JSON) sets the base URL; the node
  appends `?id=...&ble=...&mac=...&root=...` while staying inside NTAG213's
  144-byte Type 2 TLV budget.
- `scripts/nfc_ndef.py` encodes/decodes NTAG213 Type 2 TLV + NDEF messages and
  can write & read-back-verify the tag using a connected Android NFC phone:

  ```sh
  # Build NDEF payload from the running node over MQTT or serial:
  python3 scripts/nfc_ndef.py encode --mqtt-host 10.0.0.24
  python3 scripts/nfc_ndef.py encode --port /dev/cu.usbmodem21201

  # Write & verify onto the Passport's NTAG213 tag via an ADB-connected Android phone:
  python3 scripts/nfc_ndef.py write-android --port /dev/cu.usbmodem21201
  ```

### The bare RISC-V heap

The Xu heap is 64 KiB and lives in the C host: `xu_host_init` grabs it with
`heap_caps_aligned_alloc` and hands it over through `xu_rt_init`. The runtime
that manages it is target specific, and the two bare targets differ:

- The **Xtensa** build has used the boundary-tag allocator
  (`src/cmd/compile/rt_heap_bare_xtensa.xu`) since the start: a sorted free
  list with coalescing, plus a bitmap that proves every block header.
- The **RISC-V** build had only a bump cursor
  (`rt_emit_alloc_bump`) and a `_rt_free` that returned immediately. Every
  dropped string, array or MQTT buffer leaked its bytes, so the 64 KiB heap
  ran dry after about a minute of running.

The symptom was easy to misread. The allocator runs out, jumps to `_rt_exit`,
and `_rt_exit` ends in `wfi`. The Xu task never yields again, so the FreeRTOS
idle task stops running and the task watchdog reports
`task_wdt: IDLE (CPU 0) did not reset the watchdog` with `xu_app` as the
running task — every five seconds, until the board reboots.

`src/cmd/compile/rt_heap_bare_rv32.xu` replaces the bump cursor with a
size-class allocator:

- 132 classes: 16-byte granularity up to 2048 bytes, then 4096, 8192, 16384
  and 32768 bytes. Each class owns one free list.
- A block is `[class:u32][size:u32][payload ...]` and the user pointer is
  `block + 8`, so payloads stay 8-byte aligned.
- `class` is the size class while the block is live and `RT_HEAP_FREED_CLASS`
  while it is on a free list, so a second free of the same pointer is a no-op
  instead of a list corruption.
- `size` is the total block size and survives the free, so the live-byte
  counter stays exact. A free block keeps its list link in its first payload
  word, which is dead storage until the block is handed out again.
- `free` checks that the block really is inside the heap before it touches a
  free list, so a foreign pointer cannot corrupt the allocator.

The allocator is single threaded by contract: the Xu runtime only runs inside
the host task, so the free lists need no lock. Masking interrupts around the
list update would also fight FreeRTOS, which owns the machine interrupt flag
on this part.

`_rt_al_oom` is a shared entry point: the checked string, array, map and
channel helpers jump to it from frames that do not carry the allocator's
saved slot, so the out-of-memory tail must not touch the stack.

The counters are exported from the object as global symbols
(`_rt_bare_heap_live`, `_rt_bare_heap_peak`, `_rt_bare_heap_allocs`,
`_rt_bare_heap_frees`, `_rt_bare_heap_error`), and the host reads them back
from an `esp_timer` heartbeat. That heartbeat runs in the timer task, so it
keeps reporting even when the Xu task is stuck — which is the window in which
a leak has to be visible.


## MQTT / HID contract

Topics: `xu/esp32/cyd/cmd`, `/result`, `/status` (override with `--topic-root`).

| op | report |
| --- | --- |
| `status` | empty |
| `advertising.start` / `stop` | empty |
| `disconnect` / `release.all` | empty |
| `hid.keyboard` | 8 bytes |
| `hid.mouse` | **5 bytes** buttons + LE X + LE Y, each axis `0..32767` |
| `hid.consumer` | 1 byte bitmap `0..31` |
| `wifi.reset` | empty |

`wifi.reset` erases the stored Wi-Fi/MQTT settings from NVS and reboots the
node into BLE provisioning mode.

## Two-stage start: BLE provisioning, then BLE HID

The node only advertises as a HID keyboard/mouse **after** it has an IP
address. The stages are:

1. **Stage 1 (no Wi-Fi yet)** — the node advertises `XuPlay-Setup-XXXX`
   (last two bytes of the Bluetooth MAC) and serves a provisioning GATT
   service:
   - `0xFF00` service
   - `0xFF01` config, write: `{"ssid","pass","mqtt_uri","root","name"}`
   - `0xFF02` status, read/notify: `{"state":"provisioning|connecting|connected|failed", ...}`

   Hold the BOOT button (GPIO0) at power-on to force this stage even when a
   Wi-Fi configuration is stored. `CONFIG_XU_FORCE_PROV` does the same for
   every boot while it is enabled.

2. **Stage 2 (Wi-Fi connected)** — on `IP_EVENT_STA_GOT_IP` the node stores
   the configuration in NVS namespace `xu_cfg`, stops the provisioning
   service, connects to the MQTT broker under `xu/esp32/<root>/cmd` and
   advertises as the HID device, serving up to four phones.

So a fresh node needs no firmware change: the Mac writes the Wi-Fi and MQTT
settings once, and every later boot skips Stage 1. `wifi.reset` sends the
node back to Stage 1.

Absolute center tap via the Xu agent:

```sh
bin/xu build examples/esp32/mqtt_agent/main.xu -o build/mqtt_agent
build/mqtt_agent BROKER_IPV4 xu/esp32/cyd '{"id":"tap-move-1","op":"hid.mouse","report":[0,255,63,255,63]}'
build/mqtt_agent BROKER_IPV4 xu/esp32/cyd '{"id":"tap-down-1","op":"hid.mouse","report":[1,255,63,255,63]}'
build/mqtt_agent BROKER_IPV4 xu/esp32/cyd '{"id":"tap-up-1","op":"hid.mouse","report":[0,255,63,255,63]}'
```

`release.all` releases at the **last** absolute point (never drags to `(0,0)`).

After flashing, forget/re-pair the phone if it previously bonded to the pure-Xu
Report Map.

## Known issues

**The dashboard ticks only while the panel answers.** `xu/screen.xu` draws the
status panel from the same task that keeps the MQTT session alive, so the draw
path has to stay cheap. Three things keep it that way:

- the spans are coalesced in C into one rectangle and pushed when the band is
  full or the segment ends, so a frame costs one panel transfer, not one per
  span;
- the transfer is pushed when the frame is complete, not every loop tick;
- a tick gives the loop its CPU back after 40 ms.

`status_lcd_active()` reports whether the panel can still be drawn on, and the
app only ticks the dashboard while that is true. A panel that stops
completing its transfers is abandoned after the first timeout instead of
burning the task, so a broken panel can no longer make the MQTT keepalive
miss, drop the node and leave the phones connected over BLE — which made the
symptom look like an MQTT problem.

**The panel draws on the Xu task's stack.** The Xu frames, the FreeRTOS call
chain and the SPI/LCD driver all share one stack, and the panel path peaks
around 12 KB. The C3 build therefore gives the task 24 KB
(`XU_TASK_STACK` in `main/xu_host.c`) and pays for it out of the Wi-Fi
buffers and the main task stack; with the default 16 KB the C3 hit the
hardware stack guard and the board panicked. `xu_host_now_ms` logs the stack
high-water mark and the free heap every five seconds, so this stays visible.

**The ESP32-C3 panel is the FoloToy AI Passport panel.** It is wired per the
vendor BSP (240x320 portrait ST7789P3, SCLK 8, MOSI 9, CS 1, DC 20, no RST,
PWM backlight on 21) and the console moved to USB Serial/JTAG to free
GPIO 20/21. See the C3 notes above.

**Only one phone name arrives per boot.** The GATT client opens one link at
a time, so with several phones connected the later peers keep an empty name
until the next connect. The node still reports every peer by BDA; bind the
missing one by hand with `pl esp bind <phone> <mqtt_topic> <slot>`.

**The GATT client channel must stay open.** The client that reads the
phone name over `0x2A00` shares the ACL link with the HID service on
classic Bluetooth. Closing it (`esp_ble_gattc_close`) tears down the
phone's own link — the phone disconnects with reason `0x16` and reconnects,
which repeats for every peer.

## Size gate

`scripts/build.sh` fails when the application `.bin` exceeds 2097152 bytes
(2 MiB) unless `--size-limit` overrides. `partitions.csv` gives the factory app
3 MiB of the 4 MiB flash: the C-only build fit the stock 1.5 MiB table, the Xu
MQTT app plus dashboard (~340 KiB of Xu code) does not.
rewrote the controller in Xu source was ~3.13 MiB and is not the size target.

## Host checks without IDF

```sh
python3 scripts/test_idf_cyd_control.py
```

## Limits

- LAN anonymous MQTT, no TLS/DNS. The broker address is fixed at build time;
  rebuild if the broker host's LAN address changes.
- Status screen is read-only; touch input is not wired yet. It can only draw
  the CJK glyphs in `status_demo/font.xu`; after changing that font, run
  `python3 scripts/gen_status_font.py` to regenerate the compact `xu/font.xu`.
- The first full dashboard frame takes ~0.8 s, mostly Xu glyph rasterization;
  later updates redraw only changed fields.
- Classic ESP32 only in this pin; S3/C3 are out of scope here.
