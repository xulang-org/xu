// Included inside xu_ui_mem.cc after lock_w/unlock_w and xdf_u32/xdf_f64 helpers.
#include "xu_ui_a11y.h"
#include <cmath>
#include <deque>
#include <map>
#include <vector>

struct XuA11ySnapshot {
  unsigned window_id = 0, canvas_id = 0, generation = 0;
  uint64_t revision = 0;
  std::vector<XuA11yNodeInfo> nodes;
  std::string strings;
};
struct XuA11yAnnouncementItem {
  unsigned live = 0;
  std::string text;
};
struct XuA11yChannel {
  XuA11ySnapshot snapshot;
  std::deque<XuA11yAnnouncementItem> announcements;
};

static std::map<uint64_t, XuA11yChannel> g_a11y_channels;
static std::atomic<XuA11yObserver> g_a11y_observer{nullptr};

static uint64_t a11y_key(unsigned canvas_id, unsigned generation) {
  return ((uint64_t)canvas_id << 32) | (uint64_t)generation;
}

void xu_ui_a11y_set_observer(XuA11yObserver observer) {
  g_a11y_observer.store(observer, std::memory_order_release);
}

static bool a11y_valid_utf8(const unsigned char *p, unsigned n) {
  return xdf_utf8(p, n) != 0;
}

static bool a11y_store_tree(const void *data, unsigned len) {
  if (!data || len < 24 || len > XU_UI_A11Y_MAX_BYTES) return false;
  const unsigned char *p = (const unsigned char *)data;
  if (memcmp(p, "XUA1", 4) != 0) return false;
  unsigned version = xdf_u32(p + 4);
  unsigned window_id = xdf_u32(p + 8);
  unsigned canvas_id = xdf_u32(p + 12);
  unsigned generation = xdf_u32(p + 16);
  unsigned node_count = xdf_u32(p + 20);
  if (version != 1u || !window_id || !canvas_id || !generation || node_count > XU_UI_A11Y_MAX_NODES) return false;
  XuA11ySnapshot snap;
  snap.window_id = window_id;
  snap.canvas_id = canvas_id;
  snap.generation = generation;
  snap.nodes.reserve(node_count);
  unsigned cursor = 24;
  for (unsigned i = 0; i < node_count; ++i) {
    // 5 * u32 (20) + 7 * f64 (56) + 3 * u32 (12) = 88 bytes fixed header per node.
    if (len - cursor < 88u) return false;
    XuA11yNodeInfo info{};
    info.id = (int32_t)xdf_u32(p + cursor);
    info.parent = (int32_t)xdf_u32(p + cursor + 4);
    info.role = xdf_u32(p + cursor + 8);
    info.states = xdf_u32(p + cursor + 12);
    info.live = xdf_u32(p + cursor + 16);
    info.x = xdf_f64(p + cursor + 20);
    info.y = xdf_f64(p + cursor + 28);
    info.width = xdf_f64(p + cursor + 36);
    info.height = xdf_f64(p + cursor + 44);
    info.value_min = xdf_f64(p + cursor + 52);
    info.value_max = xdf_f64(p + cursor + 60);
    info.value_now = xdf_f64(p + cursor + 68);
    unsigned name_len = xdf_u32(p + cursor + 76);
    unsigned desc_len = xdf_u32(p + cursor + 80);
    unsigned val_len = xdf_u32(p + cursor + 84);
    cursor += 88u;
    if (name_len > len - cursor) return false;
    const unsigned char *name_ptr = p + cursor; cursor += name_len;
    if (desc_len > len - cursor) return false;
    const unsigned char *desc_ptr = p + cursor; cursor += desc_len;
    if (val_len > len - cursor) return false;
    const unsigned char *val_ptr = p + cursor; cursor += val_len;
    if (!a11y_valid_utf8(name_ptr, name_len) || !a11y_valid_utf8(desc_ptr, desc_len) || !a11y_valid_utf8(val_ptr, val_len)) return false;
    if (!std::isfinite(info.x) || !std::isfinite(info.y) || !std::isfinite(info.width) || !std::isfinite(info.height)) return false;
    if (!std::isfinite(info.value_min) || !std::isfinite(info.value_max) || !std::isfinite(info.value_now)) return false;
    // Enforce secret redaction at the C boundary regardless of caller.
    if (info.role == XU_UI_A11Y_ROLE_PASSWORD || (info.states & XU_UI_A11Y_STATE_PASSWORD)) {
      val_len = 0;
    }
    info.name_off = (uint32_t)snap.strings.size();
    info.name_len = name_len;
    snap.strings.append((const char *)name_ptr, name_len);
    info.desc_off = (uint32_t)snap.strings.size();
    info.desc_len = desc_len;
    snap.strings.append((const char *)desc_ptr, desc_len);
    info.value_off = (uint32_t)snap.strings.size();
    info.value_len = val_len;
    snap.strings.append((const char *)val_ptr, val_len);
    snap.nodes.push_back(info);
  }
  if (cursor != len) return false;
  uint64_t rev = 0;
  lock_w();
  auto &ch = g_a11y_channels[a11y_key(canvas_id, generation)];
  snap.revision = ch.snapshot.revision + 1u;
  rev = snap.revision;
  ch.snapshot = std::move(snap);
  unlock_w();
  XuA11yObserver obs = g_a11y_observer.load(std::memory_order_acquire);
  if (obs) obs(window_id, canvas_id, generation, rev);
  return true;
}

static bool a11y_store_announcement(const void *data, unsigned len) {
  if (!data || len == 0 || len > XU_UI_A11Y_MAX_ANNOUNCE_BYTES) return false;
  std::string s((const char *)data, len);
  size_t p1 = s.find('\t');
  size_t p2 = p1 == std::string::npos ? p1 : s.find('\t', p1 + 1);
  size_t p3 = p2 == std::string::npos ? p2 : s.find('\t', p2 + 1);
  size_t p4 = p3 == std::string::npos ? p3 : s.find('\t', p3 + 1);
  if (p1 == std::string::npos || p2 == std::string::npos || p3 == std::string::npos || p4 == std::string::npos) return false;
  uint64_t win = 0, canvas = 0, gen = 0, live = 0;
  if (!request_number(s.data(), (unsigned)p1, UINT32_MAX, &win) || !win) return false;
  if (!request_number(s.data() + p1 + 1, (unsigned)(p2 - p1 - 1), UINT32_MAX, &canvas) || !canvas) return false;
  if (!request_number(s.data() + p2 + 1, (unsigned)(p3 - p2 - 1), UINT32_MAX, &gen) || !gen) return false;
  if (!request_number(s.data() + p3 + 1, (unsigned)(p4 - p3 - 1), 2u, &live)) return false;
  std::string msg = s.substr(p4 + 1);
  if (msg.empty() || !a11y_valid_utf8((const unsigned char *)msg.data(), (unsigned)msg.size())) return false;
  lock_w();
  auto &ch = g_a11y_channels[a11y_key((unsigned)canvas, (unsigned)gen)];
  if (ch.announcements.size() >= 64u) ch.announcements.pop_front();
  ch.announcements.push_back(XuA11yAnnouncementItem{(unsigned)live, std::move(msg)});
  unlock_w();
  return true;
}

uint64_t xu_ui_a11y_revision(unsigned canvas_id, unsigned generation) {
  lock_r();
  auto it = g_a11y_channels.find(a11y_key(canvas_id, generation));
  uint64_t rev = it == g_a11y_channels.end() ? 0 : it->second.snapshot.revision;
  unlock_r();
  return rev;
}

unsigned xu_ui_a11y_copy_nodes(unsigned canvas_id, unsigned generation,
                               XuA11yNodeInfo *out_nodes, unsigned max_nodes,
                               char *out_strings, unsigned max_strings,
                               uint64_t *out_revision) {
  lock_r();
  auto it = g_a11y_channels.find(a11y_key(canvas_id, generation));
  if (it == g_a11y_channels.end()) {
    if (out_revision) *out_revision = 0;
    unlock_r();
    return 0;
  }
  const auto &snap = it->second.snapshot;
  unsigned total = (unsigned)snap.nodes.size();
  if (out_revision) *out_revision = snap.revision;
  if (out_nodes && max_nodes > 0) {
    unsigned n = total < max_nodes ? total : max_nodes;
    memcpy(out_nodes, snap.nodes.data(), n * sizeof(XuA11yNodeInfo));
  }
  if (out_strings && max_strings > 0 && !snap.strings.empty()) {
    unsigned n = (unsigned)snap.strings.size();
    if (n > max_strings) n = max_strings;
    memcpy(out_strings, snap.strings.data(), n);
  }
  unlock_r();
  return total;
}

unsigned xu_ui_a11y_take_announcement(unsigned canvas_id, unsigned generation,
                                      unsigned *out_live, char *out_buf, unsigned max_buf) {
  lock_w();
  auto it = g_a11y_channels.find(a11y_key(canvas_id, generation));
  if (it == g_a11y_channels.end() || it->second.announcements.empty()) {
    unlock_w();
    return 0;
  }
  auto item = std::move(it->second.announcements.front());
  it->second.announcements.pop_front();
  unlock_w();
  if (out_live) *out_live = item.live;
  unsigned n = (unsigned)item.text.size();
  if (out_buf && max_buf > 0) {
    unsigned copy = n < max_buf - 1u ? n : max_buf - 1u;
    memcpy(out_buf, item.text.data(), copy);
    out_buf[copy] = '\0';
    return copy;
  }
  return n;
}

void xu_ui_a11y_post_action(unsigned window_id, unsigned canvas_id, unsigned generation,
                            int32_t node_id, unsigned action_kind) {
  if (!window_id || !canvas_id || !generation || node_id <= 0 || action_kind == 0) return;
  char line[128];
  snprintf(line, sizeof(line), "a11y_action\t%u\t%u\t%u\t%d\t%u",
           window_id, canvas_id, generation, (int)node_id, action_kind);
  xu_ui_mem_append("xu_ui_shell_event.txt", line, 1);
}

static void a11y_close_canvas(unsigned canvas_id, unsigned generation) {
  // Caller holds lock_w().
  g_a11y_channels.erase(a11y_key(canvas_id, generation));
}
