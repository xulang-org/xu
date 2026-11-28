#!/usr/bin/env python3
"""Render the status dashboard off-device and audit the layout.

The panel is real hardware, so the only way to check the layout without
looking at the screen is to reproduce it. This script reads the glyph
bitmaps straight out of the Xu font module (xu/font.xu) and replays the
layout of status_demo/ui.xu, so the preview follows the shipped font and
the shipped geometry instead of a copy that can drift.

    python3 scripts/render_preview.py --out /tmp/dashboard.png

It prints an audit: every glyph box must sit inside the panel, and no two
text runs may overlap.
"""
import argparse
import os
import re
import sys

HERE = os.path.abspath(os.path.dirname(__file__))
REPO = os.path.abspath(os.path.join(HERE, "..", "..", "..", ".."))
FONT_XU = os.path.join(REPO, "examples", "esp32", "idf_cyd", "xu", "font.xu")

# status_demo/ui.xu
UI_BG = 0x0842
UI_SURFACE = 0x18E3
UI_BORDER = 0x2965
UI_TEXT = 0xFFFF
UI_MUTED = 0x9CD3
UI_BLUE = 0x2BD9
UI_GREEN = 0x2DE5


def load_font(path):
    """Pull FONT_ASCII / FONT_CJK / FONT_CJK_CODES out of the Xu module."""
    text = open(path, encoding="utf-8").read()
    tables = {}
    for name in ("FONT_ASCII", "FONT_CJK", "FONT_CJK_CODES"):
        m = re.search(r'const %s = "([0-9a-f]*)"' % name, text)
        if not m:
            raise SystemExit("font table %s not found in %s" % (name, path))
        tables[name] = m.group(1)
    return tables


def font_hex(data, at, digits):
    v = 0
    for i in range(digits):
        c = ord(data[at + i])
        d = c - 48
        if c >= 97:
            d = c - 87
        v = (v << 4) | d
    return v


def cjk_index(codes, code):
    lo, hi = 0, len(codes) // 4 - 1
    while lo <= hi:
        mid = (lo + hi) // 2
        value = font_hex(codes, mid * 4, 4)
        if value == code:
            return mid
        if value < code:
            lo = mid + 1
        else:
            hi = mid - 1
    return -1


def font_bits(tables, code, row):
    """Mirror of font_bits() in xu/font.xu: MSB is the left pixel."""
    if row < 0 or row >= 16:
        return 0
    if 32 <= code < 127:
        ascii_table = tables["FONT_ASCII"]
        return font_hex(ascii_table, ((code - 32) * 16 + row) * 2, 2) << 8
    index = cjk_index(tables["FONT_CJK_CODES"], code)
    if index < 0:
        return 0
    cjk = tables["FONT_CJK"]
    return font_hex(cjk, (index * 16 + row) * 4, 4)


def text_code(data, at):
    if at >= len(data):
        return 32
    a = data[at]
    if a < 128:
        return a
    if a >= 224 and a < 240 and at + 2 < len(data):
        return ((a & 15) << 12) | ((data[at + 1] & 63) << 6) | (data[at + 2] & 63)
    return 63


def text_step(data, at):
    if at < len(data) and data[at] >= 224 and data[at] < 240 and at + 2 < len(data):
        return 3
    return 1


def text_bits(tables, text, column, row, count):
    """Mirror of text_bits() in status_demo/ui.xu."""
    data = text.encode("utf-8")
    at = 0
    left = 0
    code = text_code(data, at)
    glyph_width = 16 if code >= 128 else 8
    while at < len(data) and left + glyph_width <= column:
        left += glyph_width
        at += text_step(data, at)
        code = text_code(data, at)
        glyph_width = 16 if code >= 128 else 8
    bits = font_bits(tables, code, row)
    mask = 0
    for j in range(count):
        pixel = column + j
        if pixel >= left + glyph_width:
            left += glyph_width
            at += text_step(data, at)
            code = text_code(data, at)
            glyph_width = 16 if code >= 128 else 8
            bits = font_bits(tables, code, row)
        if at < len(data) and (bits & (1 << (15 - (pixel - left)))) != 0:
            mask |= 1 << j
    return mask


def glyph_runs(text):
    """Per-glyph (offset, width) of a UTF-8 string, as the rasteriser walks it."""
    data = text.encode("utf-8")
    runs = []
    at = 0
    left = 0
    while at < len(data):
        code = text_code(data, at)
        width = 16 if code >= 128 else 8
        runs.append((left, width, code))
        left += width
        at += text_step(data, at)
    return runs


def rgb565_to_rgb888(color):
    r = (color >> 11) & 0x1F
    g = (color >> 5) & 0x3F
    b = color & 0x1F
    return ((r * 255 + 15) // 31, (g * 255 + 31) // 63, (b * 255 + 15) // 31)


class Panel:
    def __init__(self, width, height):
        self.w = width
        self.h = height
        self.px = [[UI_BG] * width for _ in range(height)]

    def fill(self, x, y, w, h, color):
        for yy in range(max(0, y), min(self.h, y + h)):
            row = self.px[yy]
            for xx in range(max(0, x), min(self.w, x + w)):
                row[xx] = color

    def text(self, x, y, text, color, width):
        """One ui_label() call: width pixels wide, 16 rows tall."""
        for row in range(16):
            column = 0
            while column < width:
                count = min(16, width - column)
                mask = text_bits(FONT, text, column, row, count)
                for j in range(count):
                    if (mask & (1 << j)) != 0:
                        tx, ty = x + column + j, y + row
                        if 0 <= tx < self.w and 0 <= ty < self.h:
                            self.px[ty][tx] = color
                column += count


def layout(width, height, rows):
    """Replay ui_frame()/ui_x()/ui_y()/ui_width() for the given panel size."""
    narrow = width < 300
    h = (height - 46) // 2
    wifi_top = 38 + h
    runs = []

    def value_x(index):
        if narrow:
            if index in (0, 4):
                return width - 100
            if index == 8:
                return width - 94
            return 70
        if index in (0, 8):
            return width - 86
        if index == 4:
            return width - 76
        return 64

    def value_width(index):
        if narrow:
            if index in (0, 4):
                return 84
            if index == 8:
                return 78
            return width - 86
        if index == 0:
            return 68
        if index == 4:
            return 58
        if index == 8:
            return 78
        return width - 82

    def value_y(index):
        if index == 0:
            return 39
        if index == 1:
            return 66
        if index == 2:
            return 83
        if index == 3:
            return 103
        if index == 4:
            return wifi_top + 6
        if index == 5:
            return wifi_top + 33
        if index == 6:
            return wifi_top + 50
        if index == 7:
            return wifi_top + 67
        return 6

    statics = [("XU WIRELESS", 10, 6, 160, UI_TEXT)]
    if narrow:
        statics += [
            ("蓝牙键鼠", 16, 39, 96, UI_TEXT),
            ("广播:", 16, 66, 48, UI_MUTED),
            ("状态:", 16, 83, 48, UI_MUTED),
            ("控制:", 16, 103, 48, UI_MUTED),
            ("无线网络", 16, wifi_top + 6, 112, UI_TEXT),
            ("网络:", 16, wifi_top + 33, 48, UI_MUTED),
            ("IP:", 16, wifi_top + 50, 48, UI_MUTED),
            ("信号:", 16, wifi_top + 67, 48, UI_MUTED),
        ]
    else:
        statics += [
            ("蓝牙键鼠", 16, 39, 96, UI_TEXT),
            ("BLE HID", 128, 39, 96, UI_MUTED),
            ("广播:", 16, 66, 48, UI_MUTED),
            ("状态:", 16, 83, 48, UI_MUTED),
            ("控制:", 16, 103, 48, UI_MUTED),
            ("无线网络", 16, wifi_top + 6, 112, UI_TEXT),
            ("WI-FI", 144, wifi_top + 6, 80, UI_MUTED),
            ("网络:", 16, wifi_top + 33, 48, UI_MUTED),
            ("IP:", 16, wifi_top + 50, 48, UI_MUTED),
            ("信号:", 16, wifi_top + 67, 48, UI_MUTED),
        ]
    for text, x, y, w, color in statics:
        runs.append(("static:" + text, text, x, y, w, color))
    for index in range(9):
        text, color = rows[index]
        runs.append(("row%d" % index, text, value_x(index), value_y(index),
                     value_width(index), color))
    return runs, h, wifi_top


def audit(runs, width, height):
    problems = []
    boxes = []
    for name, text, x, y, w, _ in runs:
        ink = 0
        for offset, gw, _code in glyph_runs(text):
            if offset >= w:
                break
            end = min(offset + gw, w)
            ink = max(ink, end)
            if x + offset < 0 or x + end > width or y < 0 or y + 16 > height:
                problems.append("%s: glyph box %d..%d x %d..%d leaves the panel"
                                % (name, x + offset, x + end, y, y + 16))
        boxes.append((name, x, x + ink, y, y + 16, text))
    for i in range(len(boxes)):
        for j in range(i + 1, len(boxes)):
            n1, x1a, x1b, y1a, y1b, t1 = boxes[i]
            n2, x2a, x2b, y2a, y2b, t2 = boxes[j]
            if x1a < x2b and x2a < x1b and y1a < y2b and y2a < y1b:
                problems.append("%s(%r) overlaps %s(%r)" % (n1, t1, n2, t2))
    return problems, boxes


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", default="/tmp/xu_dashboard.png")
    ap.add_argument("--width", type=int, default=240)
    ap.add_argument("--height", type=int, default=320)
    ap.add_argument("--invert", action="store_true",
                    help="apply INVON, the polarity the AI Passport panel ships with")
    args = ap.parse_args()

    global FONT
    FONT = load_font(FONT_XU)

    rows = [
        ("广播中", UI_BLUE),
        ("XU-CYD-02", UI_TEXT),
        ("等待连接", UI_MUTED),
        ("probe-1 ok", UI_GREEN),
        ("已连接", UI_GREEN),
        ("MJ Team 2.4G", UI_TEXT),
        ("10.0.0.20", UI_GREEN),
        ("-43 dBm / MQTT OK", UI_MUTED),
        ("BOTH", UI_BLUE),
    ]

    runs, h, wifi_top = layout(args.width, args.height, rows)
    panel = Panel(args.width, args.height)
    panel.fill(0, 0, args.width, 29, UI_SURFACE)
    panel.fill(8, 33, args.width - 16, h, UI_SURFACE)
    panel.fill(8, wifi_top, args.width - 16, h, UI_SURFACE)
    panel.fill(14, 61, args.width - 28, 1, UI_BORDER)
    panel.fill(14, wifi_top + 28, args.width - 28, 1, UI_BORDER)
    for _name, text, x, y, w, color in runs:
        panel.text(x, y, text, color, w)

    problems, boxes = audit(runs, args.width, args.height)

    from PIL import Image
    img = Image.new("RGB", (args.width, args.height))
    if args.invert:
        # INVON (0x21) makes the panel show the complement of every pixel.
        img.putdata([tuple(255 - c for c in rgb565_to_rgb888(c))
                     for row in panel.px for c in row])
    else:
        img.putdata([rgb565_to_rgb888(c) for row in panel.px for c in row])
    img = img.resize((args.width * 2, args.height * 2), Image.NEAREST)
    img.save(args.out)

    print("panel      : %dx%d (%s)" % (args.width, args.height,
                                       "portrait" if args.width < 300 else "landscape"))
    print("card height: %d  wifi_top: %d" % (h, wifi_top))
    for name, _text, x, y, w, _color in runs:
        print("  %-10s x=%3d y=%3d w=%3d" % (name, x, y, w))
    print("preview    : %s" % args.out)
    if problems:
        print("AUDIT FAILED")
        for p in problems:
            print("  " + p)
        return 1
    print("AUDIT OK: every glyph box is inside the panel, no two runs overlap")
    return 0


if __name__ == "__main__":
    sys.exit(main())
