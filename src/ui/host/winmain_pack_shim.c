/* Pack entry: embed icon + www + optional WebView2Loader, then Xu _xu_main. */
#define WIN32_LEAN_AND_MEAN
#include <stdio.h>
#include <string.h>
#include <stdint.h>
#include <windows.h>
#include "xu_ui_mem.h"
#include "xu_pack_assets.h"
#include "xu_ui_text.h"

typedef void (WINAPI *ExitProcessFn)(UINT);

extern const unsigned char xu_pack_icon_png[];
extern const unsigned int xu_pack_icon_png_len;

extern const unsigned char xu_pack_webview2_loader[];
extern const unsigned int xu_pack_webview2_loader_len;

static int write_bytes(const char *path, const void *data, DWORD n) {
  HANDLE h = CreateFileA(path, GENERIC_WRITE, 0, NULL, CREATE_ALWAYS,
                         FILE_ATTRIBUTE_NORMAL, NULL);
  if (h == INVALID_HANDLE_VALUE) return 0;
  DWORD w = 0;
  BOOL ok = WriteFile(h, data, n, &w, NULL);
  CloseHandle(h);
  return ok && w == n;
}

static void sha256_compress(uint32_t state[8], const unsigned char block[64]) {
  static const uint32_t k[64] = {
    0x428a2f98u, 0x71374491u, 0xb5c0fbcfu, 0xe9b5dba5u, 0x3956c25bu, 0x59f111f1u, 0x923f82a4u, 0xab1c5ed5u,
    0xd807aa98u, 0x12835b01u, 0x243185beu, 0x550c7dc3u, 0x72be5d74u, 0x80deb1feu, 0x9bdc06a7u, 0xc19bf174u,
    0xe49b69c1u, 0xefbe4786u, 0x0fc19dc6u, 0x240ca1ccu, 0x2de92c6fu, 0x4a7484aau, 0x5cb0a9dcu, 0x76f988dau,
    0x983e5152u, 0xa831c66du, 0xb00327c8u, 0xbf597fc7u, 0xc6e00bf3u, 0xd5a79147u, 0x06ca6351u, 0x14292967u,
    0x27b70a85u, 0x2e1b2138u, 0x4d2c6dfcu, 0x53380d13u, 0x650a7354u, 0x766a0abbu, 0x81c2c92eu, 0x92722c85u,
    0xa2bfe8a1u, 0xa81a664bu, 0xc24b8b70u, 0xc76c51a3u, 0xd192e819u, 0xd6990624u, 0xf40e3585u, 0x106aa070u,
    0x19a4c116u, 0x1e376c08u, 0x2748774cu, 0x34b0bcb5u, 0x391c0cb3u, 0x4ed8aa4au, 0x5b9cca4fu, 0x682e6ff3u,
    0x748f82eeu, 0x78a5636fu, 0x84c87814u, 0x8cc70208u, 0x90befffau, 0xa4506cebu, 0xbef9a3f7u, 0xc67178f2u
  };
  uint32_t w[64], a, b, c, d, e, f, g, h;
  for (int i = 0; i < 16; i++) {
    w[i] = ((uint32_t)block[i * 4] << 24) | ((uint32_t)block[i * 4 + 1] << 16) |
           ((uint32_t)block[i * 4 + 2] << 8) | (uint32_t)block[i * 4 + 3];
  }
  for (int i = 16; i < 64; i++) {
    uint32_t s0 = ((w[i - 15] >> 7) | (w[i - 15] << 25)) ^
                  ((w[i - 15] >> 18) | (w[i - 15] << 14)) ^ (w[i - 15] >> 3);
    uint32_t s1 = ((w[i - 2] >> 17) | (w[i - 2] << 15)) ^
                  ((w[i - 2] >> 19) | (w[i - 2] << 13)) ^ (w[i - 2] >> 10);
    w[i] = w[i - 16] + s0 + w[i - 7] + s1;
  }
  a = state[0]; b = state[1]; c = state[2]; d = state[3];
  e = state[4]; f = state[5]; g = state[6]; h = state[7];
  for (int i = 0; i < 64; i++) {
    uint32_t S1 = ((e >> 6) | (e << 26)) ^ ((e >> 11) | (e << 21)) ^ ((e >> 25) | (e << 7));
    uint32_t ch = (e & f) ^ ((~e) & g);
    uint32_t t1 = h + S1 + ch + k[i] + w[i];
    uint32_t S0 = ((a >> 2) | (a << 30)) ^ ((a >> 13) | (a << 19)) ^ ((a >> 22) | (a << 10));
    uint32_t maj = (a & b) ^ (a & c) ^ (b & c);
    uint32_t t2 = S0 + maj;
    h = g; g = f; f = e; e = d + t1;
    d = c; c = b; b = a; a = t1 + t2;
  }
  state[0] += a; state[1] += b; state[2] += c; state[3] += d;
  state[4] += e; state[5] += f; state[6] += g; state[7] += h;
}

typedef struct {
  uint32_t state[8];
  uint64_t total;
  unsigned char buf[64];
  size_t fill;
} XuSha256;

static void sha256_init(XuSha256 *ctx) {
  ctx->state[0] = 0x6a09e667u; ctx->state[1] = 0xbb67ae85u;
  ctx->state[2] = 0x3c6ef372u; ctx->state[3] = 0xa54ff53au;
  ctx->state[4] = 0x510e527fu; ctx->state[5] = 0x9b05688cu;
  ctx->state[6] = 0x1f83d9abu; ctx->state[7] = 0x5be0cd19u;
  ctx->total = 0;
  ctx->fill = 0;
}

static void sha256_update(XuSha256 *ctx, const unsigned char *data, size_t len) {
  ctx->total += (uint64_t)len;
  while (len > 0) {
    size_t take = 64 - ctx->fill;
    if (take > len) take = len;
    memcpy(ctx->buf + ctx->fill, data, take);
    ctx->fill += take;
    data += take;
    len -= take;
    if (ctx->fill == 64) {
      sha256_compress(ctx->state, ctx->buf);
      ctx->fill = 0;
    }
  }
}

static void sha256_final(XuSha256 *ctx, unsigned char digest[32]) {
  uint64_t bits = ctx->total * 8ULL;
  unsigned char pad = 0x80;
  sha256_update(ctx, &pad, 1);
  pad = 0;
  while (ctx->fill != 56) sha256_update(ctx, &pad, 1);
  unsigned char len_be[8];
  for (int i = 0; i < 8; i++) len_be[i] = (unsigned char)(bits >> ((7 - i) * 8));
  /* Append without modifying ctx->total again */
  memcpy(ctx->buf + 56, len_be, 8);
  sha256_compress(ctx->state, ctx->buf);
  for (int i = 0; i < 8; i++) {
    digest[i * 4] = (unsigned char)(ctx->state[i] >> 24);
    digest[i * 4 + 1] = (unsigned char)(ctx->state[i] >> 16);
    digest[i * 4 + 2] = (unsigned char)(ctx->state[i] >> 8);
    digest[i * 4 + 3] = (unsigned char)ctx->state[i];
  }
}

static int file_matches_loader_sha256(const char *path) {
  HANDLE h = CreateFileA(path, GENERIC_READ, FILE_SHARE_READ, NULL, OPEN_EXISTING,
                         FILE_ATTRIBUTE_NORMAL, NULL);
  if (h == INVALID_HANDLE_VALUE) return 0;
  XuSha256 disk_ctx, mem_ctx;
  unsigned char disk_hash[32], mem_hash[32], buf[4096];
  DWORD total = 0, got = 0;
  sha256_init(&disk_ctx);
  while (ReadFile(h, buf, sizeof(buf), &got, NULL) && got > 0) {
    if (total > xu_pack_webview2_loader_len || got > xu_pack_webview2_loader_len - total) {
      CloseHandle(h);
      return 0;
    }
    sha256_update(&disk_ctx, buf, got);
    total += got;
  }
  CloseHandle(h);
  if (total != xu_pack_webview2_loader_len) return 0;
  sha256_final(&disk_ctx, disk_hash);
  sha256_init(&mem_ctx);
  sha256_update(&mem_ctx, xu_pack_webview2_loader, xu_pack_webview2_loader_len);
  sha256_final(&mem_ctx, mem_hash);
  return memcmp(disk_hash, mem_hash, 32) == 0;
}

static int write_loader_to(const char *dir) {
  char path[MAX_PATH];
  WIN32_FILE_ATTRIBUTE_DATA fad;
  int n;
  if (!dir || !dir[0]) return 0;
  n = snprintf(path, MAX_PATH, "%s\\WebView2Loader.dll", dir);
  if (n <= 0 || n >= MAX_PATH) return 0;
  if (GetFileAttributesExA(path, GetFileExInfoStandard, &fad) &&
      fad.nFileSizeHigh == 0 &&
      fad.nFileSizeLow == xu_pack_webview2_loader_len &&
      file_matches_loader_sha256(path)) {
    return 1;
  }
  return write_bytes(path, xu_pack_webview2_loader, xu_pack_webview2_loader_len);
}

static int write_loader_beside_exe(void) {
  char path[MAX_PATH];
  char *slash;
  DWORD n = GetModuleFileNameA(NULL, path, MAX_PATH);
  if (n == 0 || n >= MAX_PATH) return 0;
  slash = strrchr(path, '\\');
  if (!slash) slash = strrchr(path, '/');
  if (!slash) return 0;
  *slash = 0;
  return write_loader_to(path);
}

static char g_log_path[MAX_PATH];
static char g_trace_path[MAX_PATH];
static HANDLE g_log_std = INVALID_HANDLE_VALUE;
static DWORD g_main_tid = 0;
static CRITICAL_SECTION g_log_cs;
static int g_log_cs_ready = 0;

static void log_write_raw(const char *s, DWORD n) {
  DWORD w = 0;
  if (!s || !n) return;
  if (g_log_cs_ready) EnterCriticalSection(&g_log_cs);
  if (g_log_std != INVALID_HANDLE_VALUE) {
    WriteFile(g_log_std, s, n, &w, NULL);
    WriteFile(g_log_std, "\r\n", 2, &w, NULL);
    FlushFileBuffers(g_log_std);
  } else if (g_log_path[0]) {
    HANDLE h = CreateFileA(g_log_path, FILE_APPEND_DATA,
                          FILE_SHARE_READ | FILE_SHARE_WRITE, NULL,
                          OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
    if (h != INVALID_HANDLE_VALUE) {
      WriteFile(h, s, n, &w, NULL);
      WriteFile(h, "\r\n", 2, &w, NULL);
      CloseHandle(h);
    }
  }
  if (g_log_cs_ready) LeaveCriticalSection(&g_log_cs);
}

static void bind_xu_stdio_to_log(void) {
  if (!g_log_path[0]) return;
  if (!g_log_cs_ready) {
    InitializeCriticalSection(&g_log_cs);
    g_log_cs_ready = 1;
  }
  g_log_std = CreateFileA(g_log_path, GENERIC_WRITE,
                         FILE_SHARE_READ | FILE_SHARE_WRITE, NULL,
                         OPEN_ALWAYS, FILE_ATTRIBUTE_NORMAL, NULL);
  if (g_log_std == INVALID_HANDLE_VALUE) return;
  SetFilePointer(g_log_std, 0, NULL, FILE_END);
  SetStdHandle(STD_OUTPUT_HANDLE, g_log_std);
  SetStdHandle(STD_ERROR_HANDLE, g_log_std);
}

static void log_line(const char *s) {
  if (!s) return;
  log_write_raw(s, (DWORD)strlen(s));
  fprintf(stderr, "%s\n", s);
  fflush(stderr);
}

static void init_log_path(void) {
  char exe[MAX_PATH];
  char *dot;
  DWORD n = GetModuleFileNameA(NULL, exe, MAX_PATH);
  g_log_path[0] = 0;
  g_trace_path[0] = 0;
  if (n == 0 || n >= MAX_PATH) {
    char tmp_dir[MAX_PATH];
    DWORD tn = GetTempPathA(MAX_PATH, tmp_dir);
    if (tn > 0 && tn < MAX_PATH) {
      snprintf(g_log_path, sizeof(g_log_path), "%sxu_ui.log", tmp_dir);
      snprintf(g_trace_path, sizeof(g_trace_path), "%sxu_ui.log.trace.txt", tmp_dir);
    }
    if (g_log_path[0]) DeleteFileA(g_log_path);
    if (g_trace_path[0]) DeleteFileA(g_trace_path);
    if (g_trace_path[0]) SetEnvironmentVariableA("XU_PACK_TRACE", g_trace_path);
    if (g_log_path[0]) SetEnvironmentVariableA("XU_UI_LOG", g_log_path);
    return;
  }
  dot = strrchr(exe, '.');
  if (dot && _stricmp(dot, ".exe") == 0) *dot = 0;
  snprintf(g_log_path, sizeof(g_log_path), "%.*s.log", (int)(sizeof(g_log_path) - 5), exe);
  snprintf(g_trace_path, sizeof(g_trace_path), "%.*s.trace.txt", (int)(sizeof(g_trace_path) - 11), exe);
  DeleteFileA(g_log_path);
  DeleteFileA(g_trace_path);
  SetEnvironmentVariableA("XU_PACK_TRACE", g_trace_path);
  SetEnvironmentVariableA("XU_UI_LOG", g_log_path);
}

static void log_ptr_module(const char *prefix, void *ptr) {
  HMODULE mod = NULL;
  char line[512];
  if (!ptr) return;
  if (GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, (LPCSTR)ptr, &mod)) {
    char path[MAX_PATH];
    DWORD n = GetModuleFileNameA(mod, path, MAX_PATH);
    if (n > 0) {
      char *fn = strrchr(path, '\\');
      if (!fn) fn = strrchr(path, '/');
      if (fn) fn++; else fn = path;
      snprintf(line, sizeof(line), "%s%p (%s+0x%llx base=%p)", prefix, ptr, fn,
               (unsigned long long)((uintptr_t)ptr - (uintptr_t)mod), (void *)mod);
      log_line(line);
      return;
    }
  }
  snprintf(line, sizeof(line), "%s%p", prefix, ptr);
  log_line(line);
}

void xu_trace(const char *msg) {
  log_line(msg);
}

static int can_read_mem(const void *ptr, size_t len) {
  uintptr_t cur = (uintptr_t)ptr;
  uintptr_t end;
  if (!ptr || len == 0 || cur > UINTPTR_MAX - len) return 0;
  end = cur + len;
  while (cur < end) {
    MEMORY_BASIC_INFORMATION mbi;
    DWORD prot;
    uintptr_t reg_end;
    if (VirtualQuery((LPCVOID)cur, &mbi, sizeof(mbi)) != sizeof(mbi)) return 0;
    if (mbi.State != MEM_COMMIT || (mbi.Protect & (PAGE_NOACCESS | PAGE_GUARD))) return 0;
    prot = mbi.Protect & 0xFFu;
    if (prot != PAGE_READONLY && prot != PAGE_READWRITE && prot != PAGE_WRITECOPY &&
        prot != PAGE_EXECUTE_READ && prot != PAGE_EXECUTE_READWRITE && prot != PAGE_EXECUTE_WRITECOPY) {
      return 0;
    }
    reg_end = (uintptr_t)mbi.BaseAddress + mbi.RegionSize;
    if (reg_end <= cur) return 0;
    cur = reg_end;
  }
  return 1;
}

static LONG WINAPI xu_veh(EXCEPTION_POINTERS *ep) {
  char msg[768];
  unsigned long code = 0;
  void *addr = NULL;
  void *rip = NULL;
  void *rsp = NULL;
  void *rbp = NULL;
  ULONG_PTR fault_op = 0;
  ULONG_PTR fault_addr = 0;
  DWORD tid = GetCurrentThreadId();

  if (ep && ep->ExceptionRecord) {
    code = (unsigned long)ep->ExceptionRecord->ExceptionCode;
    addr = ep->ExceptionRecord->ExceptionAddress;
    if (ep->ExceptionRecord->NumberParameters >= 2) {
      fault_op = ep->ExceptionRecord->ExceptionInformation[0];
      fault_addr = ep->ExceptionRecord->ExceptionInformation[1];
    }
  }
  if (code == 0x40010006UL || code == 0x4001000AUL)
    return EXCEPTION_CONTINUE_SEARCH;
  if (ep && ep->ContextRecord) {
#if defined(__aarch64__) || defined(_M_ARM64)
    rip = (void *)(uintptr_t)ep->ContextRecord->Pc;
    rsp = (void *)(uintptr_t)ep->ContextRecord->Sp;
    rbp = (void *)(uintptr_t)ep->ContextRecord->Fp;
#else
    rip = (void *)(uintptr_t)ep->ContextRecord->Rip;
    rsp = (void *)(uintptr_t)ep->ContextRecord->Rsp;
    rbp = (void *)(uintptr_t)ep->ContextRecord->Rbp;
    {
      char regs[512];
      snprintf(regs, sizeof(regs),
        "rax=%016llx rbx=%016llx rcx=%016llx rdx=%016llx\n"
        "rsi=%016llx rdi=%016llx rbp=%016llx rsp=%016llx\n"
        "r8 =%016llx r9 =%016llx r10=%016llx r11=%016llx\n"
        "r12=%016llx r13=%016llx r14=%016llx r15=%016llx",
        (unsigned long long)ep->ContextRecord->Rax,
        (unsigned long long)ep->ContextRecord->Rbx,
        (unsigned long long)ep->ContextRecord->Rcx,
        (unsigned long long)ep->ContextRecord->Rdx,
        (unsigned long long)ep->ContextRecord->Rsi,
        (unsigned long long)ep->ContextRecord->Rdi,
        (unsigned long long)ep->ContextRecord->Rbp,
        (unsigned long long)ep->ContextRecord->Rsp,
        (unsigned long long)ep->ContextRecord->R8,
        (unsigned long long)ep->ContextRecord->R9,
        (unsigned long long)ep->ContextRecord->R10,
        (unsigned long long)ep->ContextRecord->R11,
        (unsigned long long)ep->ContextRecord->R12,
        (unsigned long long)ep->ContextRecord->R13,
        (unsigned long long)ep->ContextRecord->R14,
        (unsigned long long)ep->ContextRecord->R15);
      log_line(regs);
    }
#endif
  }
  snprintf(msg, sizeof(msg),
           "VEH exception 0x%08lX (op=%llu addr=%p) at %p rip=%p rsp=%p tid=%lu (main=%lu)",
           code, (unsigned long long)fault_op, (void *)fault_addr, addr, rip, rsp,
           (unsigned long)tid, (unsigned long)g_main_tid);
  log_line(msg);

  log_ptr_module("  rip in module: ", rip);

  /* Walk RBP frame pointer chain */
  if (rbp) {
    void **frame = (void **)rbp;
    for (int f = 0; f < 16 && frame; f++) {
      char prefix[64];
      void *next;
      void *ret;
      if (!can_read_mem(frame, sizeof(void *) * 2)) {
        log_line("  frame: invalid rbp pointer");
        break;
      }
      next = frame[0];
      ret = frame[1];
      snprintf(prefix, sizeof(prefix), "  frame #%d rbp=%p ret=", f, (void *)frame);
      log_ptr_module(prefix, ret);
      if ((uintptr_t)next <= (uintptr_t)frame || (uintptr_t)next - (uintptr_t)frame > 0x1000000)
        break;
      frame = (void **)next;
    }
  }

  /* Scan stack words for pointers into loaded modules */
  if (rsp) {
    void **sp = (void **)rsp;
    char stack_msg[512];
    if (can_read_mem(sp, sizeof(void *) * 8)) {
      snprintf(stack_msg, sizeof(stack_msg),
               "stack: %p %p %p %p %p %p %p %p",
               sp[0], sp[1], sp[2], sp[3], sp[4], sp[5], sp[6], sp[7]);
      log_line(stack_msg);
    }
    for (int i = 0; i < 64; i++) {
      char prefix[64];
      HMODULE smod = NULL;
      if (!can_read_mem(&sp[i], sizeof(void *))) break;
      if (GetModuleHandleExA(GET_MODULE_HANDLE_EX_FLAG_FROM_ADDRESS | GET_MODULE_HANDLE_EX_FLAG_UNCHANGED_REFCOUNT, (LPCSTR)sp[i], &smod)) {
        snprintf(prefix, sizeof(prefix), "  stack[%02d]=%p -> ", i, sp[i]);
        log_ptr_module(prefix, sp[i]);
      }
    }
  }

  return EXCEPTION_CONTINUE_SEARCH;
}

static LONG WINAPI xu_unhandled(EXCEPTION_POINTERS *ep) {
  char msg[384];
  unsigned long code = 0;
  void *addr = NULL;
  if (ep && ep->ExceptionRecord) {
    code = (unsigned long)ep->ExceptionRecord->ExceptionCode;
    addr = ep->ExceptionRecord->ExceptionAddress;
  }
  snprintf(msg, sizeof(msg),
           "Xu crashed (exception 0x%08lX at %p).\r\nSee .log / .trace.txt next to exe.",
           code, addr);
  log_line(msg);
  {
    char dbg[8];
    if (GetEnvironmentVariableA("XU_UI_DEBUG", dbg, sizeof(dbg)) > 0 && dbg[0] == '1')
      MessageBoxA(NULL, msg, "Xu", MB_OK | MB_ICONERROR);
  }
  return EXCEPTION_EXECUTE_HANDLER;
}

static ExitProcessFn g_real_ExitProcess = NULL;

static void WINAPI hooked_ExitProcess(UINT code) {
  char msg[320];
  if (g_real_ExitProcess) g_real_ExitProcess(code);
  (void)code;
  (void)msg;
}

static void hook_exit_process(void) {
  HMODULE base = GetModuleHandleA(NULL);
  IMAGE_DOS_HEADER *dos;
  IMAGE_NT_HEADERS *nt;
  IMAGE_IMPORT_DESCRIPTOR *imp;
  if (!base) return;
  dos = (IMAGE_DOS_HEADER *)base;
  if (dos->e_magic != IMAGE_DOS_SIGNATURE) return;
  nt = (IMAGE_NT_HEADERS *)((char *)base + dos->e_lfanew);
  if (nt->Signature != IMAGE_NT_SIGNATURE) return;
  if (!nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT].VirtualAddress) return;
  imp = (IMAGE_IMPORT_DESCRIPTOR *)((char *)base +
        nt->OptionalHeader.DataDirectory[IMAGE_DIRECTORY_ENTRY_IMPORT].VirtualAddress);
  for (; imp->Name; imp++) {
    char *dll = (char *)base + imp->Name;
    IMAGE_THUNK_DATA *thunk;
    IMAGE_THUNK_DATA *orig;
    if (!dll) continue;
    if (_stricmp(dll, "KERNEL32.dll") != 0 && _stricmp(dll, "kernel32.dll") != 0) continue;
    if (!imp->OriginalFirstThunk || !imp->FirstThunk) continue;
    thunk = (IMAGE_THUNK_DATA *)((char *)base + imp->FirstThunk);
    orig = (IMAGE_THUNK_DATA *)((char *)base + imp->OriginalFirstThunk);
    for (; thunk->u1.Function; thunk++, orig++) {
      IMAGE_IMPORT_BY_NAME *nm;
      DWORD old = 0;
      if (orig->u1.Ordinal & IMAGE_ORDINAL_FLAG) continue;
      nm = (IMAGE_IMPORT_BY_NAME *)((char *)base + (DWORD)orig->u1.AddressOfData);
      if (!nm || strcmp(nm->Name, "ExitProcess") != 0) continue;
      if (!g_real_ExitProcess) g_real_ExitProcess = (ExitProcessFn)(uintptr_t)thunk->u1.Function;
      if (!VirtualProtect(&thunk->u1.Function, sizeof(void *), PAGE_READWRITE, &old))
        continue;
      thunk->u1.Function = (ULONGLONG)(uintptr_t)hooked_ExitProcess;
      VirtualProtect(&thunk->u1.Function, sizeof(void *), old, &old);
      log_line("hooked ExitProcess");
    }
  }
}

static void maybe_alloc_console(void) {
  char buf[8];
  int want = 0;
  DWORD n = GetEnvironmentVariableA("XU_UI_CONSOLE", buf, sizeof(buf));
  if (n > 0 && buf[0] == '1') want = 1;
  {
    const char *cl = GetCommandLineA();
    if (cl && strstr(cl, "--console")) want = 1;
  }
  if (!want) return;
  FreeConsole();
  if (!AllocConsole()) {
    log_line("AllocConsole failed");
    return;
  }
  SetConsoleTitleA("Xu UI debug console");
  freopen("CONOUT$", "w", stdout);
  freopen("CONOUT$", "w", stderr);
  freopen("CONIN$", "r", stdin);
  if (g_log_std != INVALID_HANDLE_VALUE) {
    SetStdHandle(STD_OUTPUT_HANDLE, g_log_std);
    SetStdHandle(STD_ERROR_HANDLE, g_log_std);
  }
}

static int xu_pack_setup(void) {
  xu_ui_set_asset_reader(xu_pack_asset_ptr);
  xu_draw_text_init();
  char exe_dir[MAX_PATH];
  char *slash;
  DWORD n;
  SetEnvironmentVariableA("XU_UI_TMP", "");
  SetEnvironmentVariableA("XU_UI_PACK", "1");
  SetEnvironmentVariableA("XU_UI_WWW", ":mem:");
  if (xu_pack_webview2_loader_len > 0) {
    if (!write_loader_beside_exe()) return 0;
    log_line("WebView2Loader beside exe");
  }
  n = GetModuleFileNameA(NULL, exe_dir, MAX_PATH);
  if (n > 0 && n < MAX_PATH) {
    slash = strrchr(exe_dir, '\\');
    if (!slash) slash = strrchr(exe_dir, '/');
    if (slash) {
      *slash = 0;
      SetCurrentDirectoryA(exe_dir);
    }
  }
  log_line("cwd pack (no xu_ui TEMP dir)");
  log_line("www=:mem: icon=:pack: bridge=:pack: mailbox=:xu:");
  return 1;
}

int WINAPI WinMain(HINSTANCE a, HINSTANCE b, LPSTR c, int d) {
  (void)a; (void)b; (void)c; (void)d;
  g_main_tid = GetCurrentThreadId();
  init_log_path();
  bind_xu_stdio_to_log();
  AddVectoredExceptionHandler(1, xu_veh);
  SetUnhandledExceptionFilter(xu_unhandled);
  log_line("WinMain begin");
  maybe_alloc_console();
  if (!xu_pack_setup()) {
    log_line("pack setup failed");
    if (xu_pack_webview2_loader_len > 0)
      MessageBoxA(NULL, "pack setup failed (WebView2Loader beside exe)", "Xu", MB_OK | MB_ICONERROR);
    return 1;
  }
  hook_exit_process();
  {
    extern void xu_force_cxx_string_syms(void);
    extern void xu_app_start(int argc, char **argv);
    log_line("before xu_force_cxx_string_syms");
    xu_force_cxx_string_syms();
    log_line("after xu_force_cxx_string_syms");
    log_line("calling xu_app_start");
    xu_app_start(0, NULL);
  }
  return 0;
}
