#include "qr_gen.h"

#include <string.h>

/* Compact ISO/IEC 18004 QR Code encoder (Byte mode, ECC-L, Versions 1..6). */

typedef struct {
    uint8_t ver;
    uint8_t size;
    uint8_t blocks;
    uint8_t data_per_blk;
    uint8_t ecc_per_blk;
    uint8_t cap_bytes;
    uint8_t align_cnt;
    uint8_t align_pos[3];
} qr_ver_info_t;

static const qr_ver_info_t QR_VERS[] = {
    {1, 21, 1, 19,  7,  17, 0, {0, 0, 0}},
    {2, 25, 1, 34, 10,  32, 2, {6, 18, 0}},
    {3, 29, 1, 55, 15,  53, 2, {6, 22, 0}},
    {4, 33, 1, 80, 20,  78, 2, {6, 26, 0}},
    {5, 37, 1, 108, 26, 106, 2, {6, 30, 0}},
    {6, 41, 2, 68, 18, 134, 3, {6, 22, 34}},
};

static uint8_t gf_mul(uint8_t x, uint8_t y) {
    uint8_t r = 0;
    for (int i = 0; i < 8; i++) {
        if (y & 1) r ^= x;
        bool hi = (x & 0x80) != 0;
        x <<= 1;
        if (hi) x ^= 0x1D; /* primitive poly 0x11D */
        y >>= 1;
    }
    return r;
}

static void rs_gen_poly(int degree, uint8_t *poly) {
    memset(poly, 0, (size_t)degree);
    poly[degree - 1] = 1;
    uint8_t root = 1;
    for (int i = 0; i < degree; i++) {
        for (int j = 0; j < degree; j++) {
            poly[j] = gf_mul(poly[j], root);
            if (j + 1 < degree) poly[j] ^= poly[j + 1];
        }
        root = gf_mul(root, 0x02);
    }
}

static void rs_compute_ecc(const uint8_t *data, int data_len, int ecc_len, uint8_t *ecc) {
    uint8_t gen[30];
    rs_gen_poly(ecc_len, gen);
    memset(ecc, 0, (size_t)ecc_len);
    for (int i = 0; i < data_len; i++) {
        uint8_t factor = data[i] ^ ecc[0];
        memmove(ecc, ecc + 1, (size_t)(ecc_len - 1));
        ecc[ecc_len - 1] = 0;
        for (int j = 0; j < ecc_len; j++) {
            ecc[j] ^= gf_mul(gen[j], factor);
        }
    }
}

static void set_mod(uint8_t *mod, uint8_t *func, int sz, int x, int y, bool dark, bool is_func) {
    if (x < 0 || y < 0 || x >= sz || y >= sz) return;
    int idx = y * sz + x;
    mod[idx] = dark ? 1 : 0;
    if (is_func) func[idx] = 1;
}

static void draw_finder(uint8_t *mod, uint8_t *func, int sz, int cx, int cy) {
    for (int dy = -4; dy <= 4; dy++) {
        for (int dx = -4; dx <= 4; dx++) {
            int ax = dx < 0 ? -dx : dx;
            int ay = dy < 0 ? -dy : dy;
            int d = ax > ay ? ax : ay;
            bool dark = (d != 2 && d != 4);
            set_mod(mod, func, sz, cx + dx, cy + dy, dark, true);
        }
    }
}

static void draw_align(uint8_t *mod, uint8_t *func, int sz, int cx, int cy) {
    for (int dy = -2; dy <= 2; dy++) {
        for (int dx = -2; dx <= 2; dx++) {
            int ax = dx < 0 ? -dx : dx;
            int ay = dy < 0 ? -dy : dy;
            int d = ax > ay ? ax : ay;
            set_mod(mod, func, sz, cx + dx, cy + dy, d != 1, true);
        }
    }
}

static void draw_format_bits(uint8_t *mod, uint8_t *func, int sz, int mask) {
    /* ECC Level L = 01; data = (1 << 3) | mask */
    int data = (1 << 3) | mask;
    int rem = data;
    for (int i = 0; i < 10; i++) rem = (rem << 1) ^ ((rem >> 9) * 0x537);
    int bits = ((data << 10) | rem) ^ 0x5412;

    for (int i = 0; i <= 5; i++) set_mod(mod, func, sz, 8, i, ((bits >> i) & 1) != 0, true);
    set_mod(mod, func, sz, 8, 7, ((bits >> 6) & 1) != 0, true);
    set_mod(mod, func, sz, 8, 8, ((bits >> 7) & 1) != 0, true);
    set_mod(mod, func, sz, 7, 8, ((bits >> 8) & 1) != 0, true);
    for (int i = 9; i < 15; i++) set_mod(mod, func, sz, 14 - i, 8, ((bits >> i) & 1) != 0, true);

    for (int i = 0; i < 8; i++) set_mod(mod, func, sz, sz - 1 - i, 8, ((bits >> i) & 1) != 0, true);
    for (int i = 8; i < 15; i++) set_mod(mod, func, sz, 8, sz - 15 + i, ((bits >> i) & 1) != 0, true);
    set_mod(mod, func, sz, 8, sz - 8, true, true);
}

static bool mask_bit(int mask, int x, int y) {
    switch (mask) {
    case 0: return ((x + y) % 2) == 0;
    case 1: return (y % 2) == 0;
    case 2: return (x % 3) == 0;
    case 3: return ((x + y) % 3) == 0;
    case 4: return (((y / 2) + (x / 3)) % 2) == 0;
    case 5: return ((x * y) % 2 + (x * y) % 3) == 0;
    case 6: return ((((x * y) % 2) + ((x * y) % 3)) % 2) == 0;
    default: return ((((x + y) % 2) + ((x * y) % 3)) % 2) == 0;
    }
}

static int penalty_score(const uint8_t *mod, int sz) {
    int pen = 0;
    for (int y = 0; y < sz; y++) {
        int run = 1;
        for (int x = 1; x < sz; x++) {
            if (mod[y * sz + x] == mod[y * sz + x - 1]) run++;
            else { if (run >= 5) pen += run - 2; run = 1; }
        }
        if (run >= 5) pen += run - 2;
    }
    for (int x = 0; x < sz; x++) {
        int run = 1;
        for (int y = 1; y < sz; y++) {
            if (mod[y * sz + x] == mod[(y - 1) * sz + x]) run++;
            else { if (run >= 5) pen += run - 2; run = 1; }
        }
        if (run >= 5) pen += run - 2;
    }
    for (int y = 0; y < sz - 1; y++) {
        for (int x = 0; x < sz - 1; x++) {
            uint8_t c = mod[y * sz + x];
            if (c == mod[y * sz + x + 1] && c == mod[(y + 1) * sz + x] && c == mod[(y + 1) * sz + x + 1]) {
                pen += 3;
            }
        }
    }
    return pen;
}

int qr_gen_encode(const char *text, size_t len, uint8_t *out_bits, size_t out_cap) {
    if (!text || !out_bits) return 0;
    const qr_ver_info_t *vi = NULL;
    for (size_t i = 0; i < sizeof(QR_VERS) / sizeof(QR_VERS[0]); i++) {
        if (len <= QR_VERS[i].cap_bytes) {
            vi = &QR_VERS[i];
            break;
        }
    }
    if (!vi) return 0;

    int sz = vi->size;
    int stride = (sz + 7) / 8;
    if ((size_t)(stride * sz) > out_cap) return 0;

    int total_data = vi->blocks * vi->data_per_blk;
    uint8_t data_cw[144];
    memset(data_cw, 0, sizeof(data_cw));

    /* Byte mode (0100), 8-bit count (Versions 1..9) */
    int bit_pos = 0;
    #define PUSH_BITS(val, nbits) do { \
        for (int _b = (nbits) - 1; _b >= 0; _b--) { \
            if (((val) >> _b) & 1) data_cw[bit_pos >> 3] |= (uint8_t)(0x80u >> (bit_pos & 7)); \
            bit_pos++; \
        } \
    } while (0)

    PUSH_BITS(0x4, 4);
    PUSH_BITS((int)len, 8);
    for (size_t i = 0; i < len; i++) PUSH_BITS((uint8_t)text[i], 8);
    int rem_bits = total_data * 8 - bit_pos;
    int term = rem_bits < 4 ? rem_bits : 4;
    PUSH_BITS(0, term);
    while ((bit_pos & 7) != 0) bit_pos++;
    int byte_pos = bit_pos >> 3;
    const uint8_t pads[2] = {0xEC, 0x11};
    for (int pi = 0; byte_pos < total_data; pi++) {
        data_cw[byte_pos++] = pads[pi & 1];
    }
    #undef PUSH_BITS

    /* Compute ECC per block and interleave */
    uint8_t ecc_blk[2][30];
    for (int b = 0; b < vi->blocks; b++) {
        rs_compute_ecc(data_cw + b * vi->data_per_blk, vi->data_per_blk, vi->ecc_per_blk, ecc_blk[b]);
    }
    uint8_t final_cw[180];
    int fc = 0;
    for (int i = 0; i < vi->data_per_blk; i++) {
        for (int b = 0; b < vi->blocks; b++) {
            final_cw[fc++] = data_cw[b * vi->data_per_blk + i];
        }
    }
    for (int i = 0; i < vi->ecc_per_blk; i++) {
        for (int b = 0; b < vi->blocks; b++) {
            final_cw[fc++] = ecc_blk[b][i];
        }
    }

    static uint8_t mod[QR_GEN_MAX_SIZE * QR_GEN_MAX_SIZE];
    static uint8_t func[QR_GEN_MAX_SIZE * QR_GEN_MAX_SIZE];
    static uint8_t best_mod[QR_GEN_MAX_SIZE * QR_GEN_MAX_SIZE];
    memset(mod, 0, sizeof(mod));
    memset(func, 0, sizeof(func));

    /* Function patterns */
    draw_finder(mod, func, sz, 3, 3);
    draw_finder(mod, func, sz, sz - 4, 3);
    draw_finder(mod, func, sz, 3, sz - 4);
    for (int i = 8; i < sz - 8; i++) {
        set_mod(mod, func, sz, i, 6, (i & 1) == 0, true);
        set_mod(mod, func, sz, 6, i, (i & 1) == 0, true);
    }
    for (int i = 0; i < vi->align_cnt; i++) {
        for (int j = 0; j < vi->align_cnt; j++) {
            int cx = vi->align_pos[i], cy = vi->align_pos[j];
            if ((cx < 10 && cy < 10) || (cx > sz - 10 && cy < 10) || (cx < 10 && cy > sz - 10)) continue;
            draw_align(mod, func, sz, cx, cy);
        }
    }
    draw_format_bits(mod, func, sz, 0);

    /* Place codewords zig-zag */
    int cw_bit = 0;
    int total_bits = fc * 8;
    int dir = -1;
    for (int right = sz - 1; right >= 1; right -= 2) {
        if (right == 6) right = 5;
        for (int vert = 0; vert < sz; vert++) {
            int y = (dir < 0) ? (sz - 1 - vert) : vert;
            for (int dx = 0; dx < 2; dx++) {
                int x = right - dx;
                if (!func[y * sz + x]) {
                    bool bit = false;
                    if (cw_bit < total_bits) {
                        bit = ((final_cw[cw_bit >> 3] >> (7 - (cw_bit & 7))) & 1) != 0;
                        cw_bit++;
                    }
                    mod[y * sz + x] = bit ? 1 : 0;
                }
            }
        }
        dir = -dir;
    }

    /* Evaluate masks 0..7 */
    int best_pen = 0x7FFFFFFF;
    static uint8_t cand[QR_GEN_MAX_SIZE * QR_GEN_MAX_SIZE];
    for (int m = 0; m < 8; m++) {
        memcpy(cand, mod, (size_t)(sz * sz));
        draw_format_bits(cand, func, sz, m);
        for (int y = 0; y < sz; y++) {
            for (int x = 0; x < sz; x++) {
                if (!func[y * sz + x] && mask_bit(m, x, y)) cand[y * sz + x] ^= 1;
            }
        }
        int p = penalty_score(cand, sz);
        if (p < best_pen) {
            best_pen = p;
            memcpy(best_mod, cand, (size_t)(sz * sz));
        }
    }

    memset(out_bits, 0, (size_t)(stride * sz));
    for (int y = 0; y < sz; y++) {
        for (int x = 0; x < sz; x++) {
            if (best_mod[y * sz + x]) {
                out_bits[y * stride + (x >> 3)] |= (uint8_t)(0x80u >> (x & 7));
            }
        }
    }
    return sz;
}
