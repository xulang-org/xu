#pragma once

#include <stdbool.h>
#include <stddef.h>
#include <stdint.h>

#ifdef __cplusplus
extern "C" {
#endif

#define QR_GEN_MAX_SIZE 41 /* Up to Version 6 (41x41, 134 bytes ECC-L) */
#define QR_GEN_MAX_BYTES (((QR_GEN_MAX_SIZE * QR_GEN_MAX_SIZE) + 7) / 8)

/* Encodes UTF-8/ASCII text as an ISO/IEC 18004 QR code (Byte mode, ECC Level L).
 * out_bits receives packed row-major 1bpp modules (MSB-first within each row:
 * stride = (size + 7) / 8 bytes per row, 1 = dark module). Returns module size
 * (21..41) or 0 on failure. */
int qr_gen_encode(const char *text, size_t len, uint8_t *out_bits, size_t out_cap);

#ifdef __cplusplus
}
#endif
