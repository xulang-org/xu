// Bounded XUA1 accessibility snapshot & announcement bridge between Xu widgets
// and native OS accessibility providers (NSAccessibility, AT-SPI2, Win32).
#pragma once
#include <stdint.h>

#define XU_UI_A11Y_MAX_NODES 4096u
#define XU_UI_A11Y_MAX_BYTES (2u * 1024u * 1024u)
#define XU_UI_A11Y_MAX_ANNOUNCE_BYTES 4096u
#define XU_UI_A11Y_ROLE_PASSWORD 44u
#define XU_UI_A11Y_STATE_PASSWORD 16384u

#ifdef __cplusplus
extern "C" {
#endif

typedef struct XuA11yNodeInfo {
  int32_t id;
  int32_t parent;
  uint32_t role;
  uint32_t states;
  uint32_t live;
  double x, y, width, height;
  double value_min, value_max, value_now;
  uint32_t name_off, name_len;
  uint32_t desc_off, desc_len;
  uint32_t value_off, value_len;
} XuA11yNodeInfo;

typedef void (*XuA11yObserver)(unsigned window_id, unsigned canvas_id, unsigned generation, uint64_t revision);

void xu_ui_a11y_set_observer(XuA11yObserver observer);
uint64_t xu_ui_a11y_revision(unsigned canvas_id, unsigned generation);
/* Copies parsed node metadata and packed UTF-8 strings for (canvas_id, generation).
 * Returns total node count in the snapshot, or 0 if absent. */
unsigned xu_ui_a11y_copy_nodes(unsigned canvas_id, unsigned generation,
                               XuA11yNodeInfo *out_nodes, unsigned max_nodes,
                               char *out_strings, unsigned max_strings,
                               uint64_t *out_revision);
/* Pops the oldest queued live-region announcement for (canvas_id, generation).
 * Returns byte length copied (excluding NUL), or 0 if empty. */
unsigned xu_ui_a11y_take_announcement(unsigned canvas_id, unsigned generation,
                                      unsigned *out_live, char *out_buf, unsigned max_buf);
/* Emits a reverse accessibility action into the shell event queue:
 * a11y_action\t<window>\t<canvas>\t<gen>\t<node_id>\t<action_kind> */
void xu_ui_a11y_post_action(unsigned window_id, unsigned canvas_id, unsigned generation,
                            int32_t node_id, unsigned action_kind);

#ifdef __cplusplus
}
#endif
