#!/usr/bin/env python3
"""Static verifier for rt_globals() layout, ABI offsets, and #ffi process slots."""
from __future__ import annotations

import argparse
import json
import os
import re
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]

CONST_RE = re.compile(r'^\s*(?:pub\s+)?const\s+([A-Z0-9_]+)\s*=\s*(-?\d+|0x[0-9a-fA-F]+)\b')
STR_CONST_RE = re.compile(r'^\s*(?:pub\s+)?const\s+([A-Z0-9_]+)\s*=\s*"([^"]+)"')
ALIAS_CONST_RE = re.compile(r'^\s*(?:pub\s+)?const\s+([A-Z0-9_]+)\s*=\s*(ffi\.[A-Z0-9_]+)\b')
INT_CALL_RE = re.compile(r'\bffi\.process_(?:ptr|get|set)\s*\(\s*([^,\)]+)')
NAMED_CALL_RE = re.compile(r'\bffi\.process_slot(?:_get|_set|_get_or_alloc)?\s*\(\s*&([^,\)]+)')
MOD_DECL_RE = re.compile(r'^\s*@(?:"([^"]+)"|([A-Za-z0-9_./-]+))', re.MULTILINE)


def parse_int_consts(path: Path) -> dict[str, int]:
    out: dict[str, int] = {}
    for line in path.read_text(encoding='utf-8').splitlines():
        m = CONST_RE.match(line)
        if m:
            out[m.group(1)] = int(m.group(2), 0)
    return out


def parse_str_consts(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in path.read_text(encoding='utf-8', errors='ignore').splitlines():
        m = STR_CONST_RE.match(line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def parse_alias_consts(path: Path) -> dict[str, str]:
    out: dict[str, str] = {}
    for line in path.read_text(encoding='utf-8', errors='ignore').splitlines():
        m = ALIAS_CONST_RE.match(line)
        if m:
            out[m.group(1)] = m.group(2)
    return out


def targets_compatible(a: str, b: str) -> bool:
    if a == 'all' or b == 'all':
        return True
    if a == b:
        return True
    pair = {a, b}
    if pair == {'hosted', 'windows'}:
        return True
    return False


def check_runtime_layout(errors: list[str]) -> set[str]:
    core_p = ROOT / 'src/runtime/core/core.xu'
    ffi_rt_p = ROOT / 'src/runtime/core/ffi.xu'
    win_p = ROOT / 'src/runtime/core/host_win.xu'
    wasi_p = ROOT / 'src/runtime/core/host_wasi.xu'
    ffi_mod_p = ROOT / 'src/ffi/mod.xu'
    uiabi_p = ROOT / 'src/internal/uiabi/mod.xu'
    rtabi_p = ROOT / 'src/xu/rtabi/rtabi.xu'
    abi_p = ROOT / 'src/runtime/ABI.json'

    core = parse_int_consts(core_p)
    ffi_rt = parse_int_consts(ffi_rt_p)
    win = parse_int_consts(win_p)
    wasi = parse_int_consts(wasi_p)
    ffi_mod = parse_int_consts(ffi_mod_p)
    uiabi = parse_int_consts(uiabi_p)
    rtabi = parse_int_consts(rtabi_p)
    abi = json.loads(abi_p.read_text(encoding='utf-8'))

    for dup in ('G_FFI_CACHE', 'G_FFI_CAP', 'G_FFI_USED'):
        if dup in ffi_rt:
            errors.append(f'src/runtime/core/ffi.xu must not redeclare {dup} (belongs in core.xu)')
    for k in wasi:
        if k.startswith('G_WASI_'):
            errors.append(f'src/runtime/core/host_wasi.xu must not redeclare {k} (belongs in core.xu)')
    for dead in ('G_WIN_ARGS', 'G_CTX_KV', 'G_CTX_KV_CNT', 'G_CTX_KV_CAP', 'G_WIN_FN2'):
        if dead in core:
            errors.append(f'src/runtime/core/core.xu still declares removed/dead slot {dead}')

    # ABI consistency checks
    gso = abi.get('global_state_offsets', {})
    ui_off = abi.get('ui_host_calls', {}).get('STATE_OFFSET')
    if uiabi.get('STATE_OFFSET') != ui_off or rtabi.get('UI_STATE_OFFSET') != ui_off:
        errors.append('UI_STATE_OFFSET mismatch across ABI.json, rtabi.xu, and uiabi/mod.xu')
    if core.get('G_MT_ACTIVE', -1) * 8 != rtabi.get('MT_ACTIVE_OFFSET') or rtabi.get('MT_ACTIVE_OFFSET') != gso.get('MT_ACTIVE_OFFSET'):
        errors.append('MT_ACTIVE_OFFSET mismatch across core.xu, rtabi.xu, and ABI.json')
    if ffi_rt.get('FFI_CLOS_SLOTS_OFF') != rtabi.get('FFI_CLOS_SLOTS_OFFSET') or rtabi.get('FFI_CLOS_SLOTS_OFFSET') != gso.get('FFI_CLOS_SLOTS_OFFSET'):
        errors.append('FFI_CLOS_SLOTS_OFFSET mismatch across ffi.xu, rtabi.xu, and ABI.json')
    if rtabi.get('CPU_FEAT_OFFSET') != gso.get('CPU_FEAT_OFFSET'):
        errors.append('CPU_FEAT_OFFSET mismatch between rtabi.xu and ABI.json')
    if rtabi.get('FFI_OBJ_GOT_OFFSET') != gso.get('FFI_OBJ_GOT_OFFSET'):
        errors.append('FFI_OBJ_GOT_OFFSET mismatch between rtabi.xu and ABI.json')

    # Codegen hardcoded-offset check
    cg_dir = ROOT / 'src/xu/codegen'
    cg_forbidden = [
        ('arm64_base.xu', re.compile(r'^\s*const\s+(?:A64_HWCAP_OFFSET|FFI_OBJ_GOT_OFFSET)\s*=\s*\d+', re.M)),
        ('aes.xu', re.compile(r'^\s*const\s+X64_CPU_FEAT_OFFSET\s*=\s*\d+', re.M)),
        ('arm64_base_runtime.xu', re.compile(r'0xF941AB89')),
        ('arm64_base_p6.xu', re.compile(r'0x9130038A')),
        ('x64_base_runtime.xu', re.compile(r'x64_(?:modrm_mem\([^\)]*,\s*848\)|lea\([^\)]*,\s*3072\))')),
        ('rv64_base.xu', re.compile(r'rv_li\([^\)]*,\s*3072\)')),
        ('rv64_base_stubs.xu', re.compile(r'rv_li\([^\)]*,\s*3072\)')),
        ('la64_base.xu', re.compile(r'la_li\([^\)]*,\s*3072\)')),
    ]
    for fname, pat in cg_forbidden:
        txt = (cg_dir / fname).read_text(encoding='utf-8')
        if pat.search(txt):
            errors.append(f'src/xu/codegen/{fname} still uses raw numeric offset instead of rtabi.*')

    # Occupancy table: (start_byte, end_byte_excl, name, target_group)
    entries: list[tuple[int, int, str, str]] = []

    def add_words(w_start: int, w_count: int, name: str, tgt: str) -> None:
        entries.append((w_start * 8, (w_start + w_count) * 8, name, tgt))

    word_slots = [
        ('G_ARGC', 'all'), ('G_ARGV', 'all'), ('G_HEAP_CUR', 'all'), ('G_HEAP_END', 'all'),
        ('G_ENVP', 'all'), ('G_SYS_R1', 'all'), ('G_SCHED', 'all'), ('G_TEST_SOFT', 'all'),
        ('G_DEBUG_FREE', 'all'), ('G_WIN_IO', 'windows'), ('G_XACP_OUTPUT', 'all'),
        ('G_FFI_CACHE', 'hosted'), ('G_FFI_CAP', 'hosted'), ('G_FFI_USED', 'hosted'),
        ('G_WASI_READY', 'wasi'), ('G_WASI_CWD', 'wasi'), ('G_WASI_PRE', 'wasi'),
        ('G_WASI_NPRE', 'wasi'), ('G_WASI_DIRS', 'wasi'), ('G_WASI_PPTR', 'wasi'),
        ('G_WASI_PLEN', 'wasi'), ('G_WASI_FULL', 'wasi'),
        ('G_MEDIUM_FREE', 'all'), ('G_MEDIUM_COUNT', 'all'),
        ('G_FD_TIMEO_CAP', 'all'), ('G_FD_TIMEO', 'all'),
        ('G_IO_SCRATCH', 'all'),
        ('G_SIGNAL_STATE', 'all'), ('G_SIGNAL_PENDING', 'all'), ('G_SIGNAL_EVENT', 'all'),
        ('G_SIGNAL_LOCK', 'all'), ('G_SIGNAL_INTEREST', 'all'), ('G_SIGNAL_ACTIVE_MASK', 'all'),
        ('G_MT_ACTIVE', 'all'), ('G_HASH_SEED', 'all'), ('G_PAGESIZE', 'all'),
        ('G_FFI_LIBS', 'hosted'), ('G_FFI_LIBS_CNT', 'hosted'),
        ('G_TZ_CACHE', 'all'), ('G_TZ_CACHE_CNT', 'all'),
        ('G_X509_CACHE', 'all'), ('G_X509_CACHE_LEN', 'all'),
        ('G_SLAB_TAIL', 'all'), ('G_ENVP_OWNED', 'all'),
        ('G_XUOS_RNG', 'xuos'), ('G_XUOS_RING', 'xuos'), ('G_XUOS_AVX2', 'xuos'),
        ('G_XUOS_SOCK', 'xuos'), ('G_MEDIUM_BYTES', 'all'), ('G_XUOS_SSE42', 'xuos'),
        ('G_XUOS_PREWARM', 'xuos'), ('G_XUOS_AES_GCM', 'xuos'),
    ]
    for name, tgt in word_slots:
        if name not in core:
            errors.append(f'core.xu missing {name}')
        else:
            add_words(core[name], 1, name, tgt)

    if 'UI_STATE_OFFSET' in rtabi:
        entries.append((rtabi['UI_STATE_OFFSET'], rtabi['UI_STATE_OFFSET'] + 8, 'UI_STATE_OFFSET', 'hosted'))
    if 'CPU_FEAT_OFFSET' in rtabi:
        entries.append((rtabi['CPU_FEAT_OFFSET'], rtabi['CPU_FEAT_OFFSET'] + 8, 'CPU_FEAT_OFFSET', 'hosted'))
    if 'G_FREE' in core and 'NCLASS' in core:
        add_words(core['G_FREE'], core['NCLASS'], 'G_FREE[0..NCLASS-1]', 'all')
    if 'PROCESS_SLOT_BASE' in ffi_mod and 'PROCESS_SLOT_COUNT' in ffi_mod:
        add_words(ffi_mod['PROCESS_SLOT_BASE'], ffi_mod['PROCESS_SLOT_COUNT'], 'PROCESS_SLOT[0..COUNT-1]', 'hosted')
    if 'G_WASI_SCRATCH' in core:
        add_words(core['G_WASI_SCRATCH'], 32, 'G_WASI_SCRATCH', 'wasi')

    # Windows WF_* slots
    if 'G_WIN_FN' in core and 'G_WIN_FN_CAP' in core:
        wf_cap = core['G_WIN_FN_CAP']
        add_words(core['G_WIN_FN'], wf_cap, 'G_WIN_FN[0..CAP-1]', 'windows')
        wf_seen: dict[int, str] = {}
        for k, v in win.items():
            if k.startswith('WF_'):
                if v < 0 or v >= wf_cap:
                    errors.append(f'host_win.xu {k}={v} outside 0..{wf_cap - 1}')
                elif v in wf_seen:
                    errors.append(f'host_win.xu duplicate WF slot {v}: {wf_seen[v]} and {k}')
                else:
                    wf_seen[v] = k

    for lk in ('G_HEAP_LOCK', 'G_SCHED_LOCK', 'G_IO_LOCK', 'G_PRINT_LOCK', 'G_FFI_LOCK', 'G_CTX_LOCK'):
        if lk in core:
            add_words(core[lk], 8, f'{lk} (cache line)', 'all')

    if 'FFI_OBJ_GOT_OFFSET' in rtabi:
        o = rtabi['FFI_OBJ_GOT_OFFSET']
        entries.append((o, o + 24, 'FFI_OBJ_GOT', 'hosted'))
    if 'FFI_CLOS_SLOTS_OFF' in ffi_rt and 'FFI_CLOS_CAP' in ffi_rt:
        o = ffi_rt['FFI_CLOS_SLOTS_OFF']
        entries.append((o, o + ffi_rt['FFI_CLOS_CAP'] * 24, 'FFI_CLOS_SLOTS', 'hosted'))
    if 'NAMED_BASE_OFF' in ffi_mod and 'NAMED_KEY_ARENA_OFF' in ffi_mod and 'NAMED_KEY_ARENA_CAP' in ffi_mod:
        o = ffi_mod['NAMED_BASE_OFF']
        sz = ffi_mod['NAMED_KEY_ARENA_OFF'] + ffi_mod['NAMED_KEY_ARENA_CAP']
        entries.append((o, o + sz, 'FFI_NAMED_SLOT_REGISTRY', 'hosted'))

    # Pairwise overlap check
    for i in range(len(entries)):
        s1, e1, n1, t1 = entries[i]
        for j in range(i + 1, len(entries)):
            s2, e2, n2, t2 = entries[j]
            if s1 < e2 and s2 < e1 and targets_compatible(t1, t2):
                errors.append(f'rt_globals overlap: {n1} [{s1}..{e1}) ({t1}) <-> {n2} [{s2}..{e2}) ({t2})')

    # Target state-block size limits
    limits = {'all': 3072, 'xuos': 4096, 'windows': 65536, 'wasi': 65536, 'hosted': 65536}
    for s, e, name, tgt in entries:
        lim = limits[tgt]
        if e > lim:
            errors.append(f'rt_globals bounds: {name} [{s}..{e}) exceeds {tgt} limit {lim}')

    # Return registered SLOT_* names in src/ffi/mod.xu
    return {k for k in ffi_mod if k.startswith('SLOT_')}


def scan_xu_files(scan_roots: list[tuple[str, Path]], allowed_int_slots: set[str], allow_legacy_in_xu: bool, errors: list[str]) -> None:
    named_keys: dict[str, tuple[str, str]] = {}  # key -> (mod_id, file:line)
    skip_dirs = {'.git', 'audit', 'reports', 'dist', 'target', 'build', 'build-xuos', 'managed_components', 'node_modules', '.pytest_cache', '.venv', 'third_party', 'tests', 'testdata', '.local'}

    for repo_name, base_dir in scan_roots:
        for dp, dn, fns in os.walk(base_dir):
            dn[:] = [d for d in dn if d not in skip_dirs]
            for fn in sorted(fns):
                if not fn.endswith('.xu'):
                    continue
                p = Path(dp) / fn
                txt = p.read_text(encoding='utf-8', errors='ignore')
                rel = f'{repo_name}/{p.relative_to(base_dir)}'
                m_mod = MOD_DECL_RE.search(txt)
                mod_id = (m_mod.group(1) or m_mod.group(2)) if m_mod else rel
                str_consts = parse_str_consts(p)
                alias_consts = parse_alias_consts(p)

                for lineno, line in enumerate(txt.splitlines(), 1):
                    # Skip pure comments
                    stripped = line.lstrip()
                    if stripped.startswith('//'):
                        continue
                    for m in INT_CALL_RE.finditer(line):
                        arg = m.group(1).strip()
                        if not allow_legacy_in_xu or repo_name != 'xu':
                            errors.append(f'{rel}:{lineno}: disallowed integer ffi.process_* call ({arg}); use ffi.process_slot*')
                        else:
                            # Must resolve to ffi.SLOT_* registered in src/ffi/mod.xu
                            resolved = alias_consts.get(arg, arg)
                            if not resolved.startswith('ffi.SLOT_') or resolved[4:] not in allowed_int_slots:
                                errors.append(f'{rel}:{lineno}: unregistered integer process slot {arg!r}')

                    for m in NAMED_CALL_RE.finditer(line):
                        expr = m.group(1).strip()
                        key: str | None = None
                        if expr.startswith('"') and expr.endswith('"'):
                            key = expr[1:-1]
                        elif expr in str_consts:
                            key = str_consts[expr]
                        if key is None:
                            continue
                        if not key:
                            errors.append(f'{rel}:{lineno}: empty named process slot key')
                            continue
                        prev = named_keys.get(key)
                        if prev is not None and prev[0] != mod_id:
                            errors.append(f'duplicate named process slot key {key!r}: {prev[1]} ({prev[0]}) <-> {rel}:{lineno} ({mod_id})')
                        elif prev is None:
                            named_keys[key] = (mod_id, f'{rel}:{lineno}')


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument('--workspace', type=Path, default=None, help='Workspace root containing sibling repos (xum, packages, horizon, zb)')
    args = ap.parse_args()

    errors: list[str] = []
    allowed_int_slots = check_runtime_layout(errors)

    scan_roots: list[tuple[str, Path]] = [('xu', ROOT / 'src')]
    if args.workspace is not None:
        ws = args.workspace.resolve()
        for sib in ('xum', 'packages', 'horizon', 'zb'):
            sp = ws / sib
            if sp.is_dir():
                scan_roots.append((sib, sp))

    scan_xu_files(scan_roots, allowed_int_slots, allow_legacy_in_xu=True, errors=errors)

    if errors:
        for e in errors:
            print('FAIL:', e, file=sys.stderr)
        return 1
    print(f'global slots check: PASS ({len(scan_roots)} scan root(s), {len(allowed_int_slots)} legacy stdlib slots)')
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
