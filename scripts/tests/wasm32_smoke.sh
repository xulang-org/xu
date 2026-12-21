#!/usr/bin/env bash
# Exercise freestanding wasm32 (_start), wasm32-wasi (--wasm-export + proc_exit),
# and full integer/f64 lowering + struct/slice RMW in Node (opt and --no-opt).
set -euo pipefail
cd "$(dirname "$0")/../.."
export XU_ROOT="$PWD"
export XU_STDLIB_ROOT="$PWD/src"
compiler=${XU:-"$PWD/bin/xu"}
command -v node >/dev/null
test -x "$compiler"

tmp=$(mktemp -d "${TMPDIR:-/tmp}/xu-wasm32-smoke.XXXXXX")
trap 'rm -rf "$tmp"' EXIT

cat > "$tmp/fold.xu" <<'EOF'
@main
fn main() int {
    r := 6 * 7
    << r
}
EOF

cat > "$tmp/add.xu" <<'EOF'
@main
fn add(a int, b int) int { << a + b }
fn main() int { << add(40, 2) }
EOF

cat > "$tmp/mul.xu" <<'EOF'
@main
pub fn mul(a int, b int) int {
    $r := a * b
    << r
}
fn main() int { << 0 }
EOF

cat > "$tmp/calls.xu" <<'EOF'
@main
pub fn recur(a int, b int) int {
    if a == 0 { << b }
    << recur(a - 1, b + 2)
}
fn main() int { << recur(20, 2) }
EOF

cat > "$tmp/f64.xu" <<'EOF'
@main

fn is_nan_f64(x f64) bool { << x != x }
fn is_neg_zero(x f64) bool { << x == 0.0 && (1.0 / x) < 0.0 }
fn is_pos_zero(x f64) bool { << x == 0.0 && (1.0 / x) > 0.0 }

fn fp_add(a f64, b f64) f64 { << a + b }
fn fp_sub(a f64, b f64) f64 { << a - b }
fn fp_mul(a f64, b f64) f64 { << a * b }
fn fp_div(a f64, b f64) f64 { << a / b }
fn fp_neg(a f64) f64 { << -a }
fn fp_from_int(a int) f64 { << f64(a) }
fn fp_to_int(a f64) int { << int(a) }
fn fp_branch(a f64, b f64) int {
    if a < b { << 1 }
    << 0
}

fn check_f64_ops() int {
    $vals := [5.5, -5.5, 2.25, 0.0]
    $nzero := -0.0
    vals.push(nzero)
    $pos_inf := 1.0 / vals[3]
    $neg_inf := -1.0 / vals[3]
    $nan_v := vals[3] / vals[3]

    // Arithmetic
    if fp_add(vals[0], vals[2]) != 7.75 { << 10 }
    if fp_sub(vals[0], vals[2]) != 3.25 { << 11 }
    if fp_mul(vals[1], vals[2]) != -12.375 { << 12 }
    if fp_div(vals[0], vals[2]) != 5.5 / 2.25 { << 13 }
    if fp_add(vals[3], vals[4]) != 0.0 { << 14 }
    if !is_pos_zero(fp_add(vals[4], vals[3])) { << 15 }
    if !is_neg_zero(fp_neg(vals[3])) { << 16 }
    if !is_pos_zero(fp_neg(vals[4])) { << 17 }
    if fp_div(1.0, vals[3]) != pos_inf { << 18 }
    if fp_div(-1.0, vals[3]) != neg_inf { << 19 }
    if !is_nan_f64(fp_add(pos_inf, neg_inf)) { << 20 }
    if !is_nan_f64(fp_mul(nan_v, vals[2])) { << 21 }

    // Comparisons & branching (including NaN and signed zero)
    if !(vals[2] < vals[0]) || (vals[0] < vals[2]) { << 30 }
    if !(vals[2] <= vals[2]) || !(vals[0] >= vals[0]) { << 31 }
    if !(vals[3] == vals[4]) || (vals[3] != vals[4]) { << 32 }
    if (nan_v == nan_v) || !(nan_v != nan_v) { << 33 }
    if (nan_v < vals[0]) || (nan_v <= vals[0]) || (nan_v > vals[0]) || (nan_v >= vals[0]) { << 34 }
    if fp_branch(vals[2], vals[0]) != 1 || fp_branch(vals[0], vals[2]) != 0 { << 35 }
    if fp_branch(nan_v, vals[0]) != 0 || fp_branch(vals[0], nan_v) != 0 { << 36 }

    // int <-> f64 conversions + truncation & saturation
    $ints := [0, 42, -42, 4294967296]
    if fp_from_int(ints[0]) != 0.0 || fp_from_int(ints[1]) != 42.0 { << 40 }
    if fp_from_int(ints[2]) != -42.0 || fp_from_int(ints[3]) != 4294967296.0 { << 41 }
    if fp_to_int(42.75) != 42 || fp_to_int(-42.75) != -42 { << 42 }
    if fp_to_int(nan_v) != 0 { << 43 }
    imax := 9223372036854775807
    imin := -9223372036854775807 - 1
    if fp_to_int(pos_inf) != imax || fp_to_int(neg_inf) != imin { << 44 }

    // Combined expression parity
    a := fp_add(1.5, 2.25)
    if int((-a * 8.0 - 2.0) / 2.0) != -16 { << 45 }
    << 0
}

fn main() int {
    << check_f64_ops()
}
EOF

cat > "$tmp/f64_rmw.xu" <<'EOF'
@main

struct FloatBox {
    guard int
    f f64
}

fn fp_field_update(box $&FloatBox, y f64) {
    box.f += y
    box.guard += 1
}

fn fp_field_update_literal(box $&FloatBox) {
    box.f += 1.5
    box.f *= 2.0
    box.f -= 0.5
}

fn fp_index_ops(a $&[]f64, i int, y f64) f64 {
    a[i] *= y
    a[i] += 1.5
    a[i] *= 2.0
    a[i] -= 0.5
    << a[i]
}

fn fp_buffer_field(a $&[]FloatBox, i int, y f64) f64 {
    a[i].f += y
    << a[i].f
}

fn int_index_add(a $&[]int, i int, y int) int {
    a[i] += y
    << a[i]
}

fn main() int {
    $ys := [2.25, -3.5, 4.0]
    $sum := 0.0
    $k := 0
    while k < ys.len {
        $box := FloatBox{guard: 17, f: 5.5}
        fp_field_update($&box, ys[k])
        if box.guard != 18 { << 50 + k }
        if box.f != 5.5 + ys[k] { << 60 + k }
        fp_field_update_literal($&box)
        want := (5.5 + ys[k] + 1.5) * 2.0 - 0.5
        if box.f != want { << 70 + k }
        sum += box.f
        k += 1
    }
    if sum != 46.0 { << 79 }

    $arr := [17.0, 2.5, 17.0]
    res := fp_index_ops($&arr, 1, 3.0)
    if res != 17.5 || arr[1] != 17.5 { << 80 }
    if arr[0] != 17.0 || arr[2] != 17.0 { << 81 }

    $boxes := [FloatBox{guard: 17, f: 23.25}, FloatBox{guard: 17, f: 10.5}, FloatBox{guard: 17, f: 23.25}]
    bres := fp_buffer_field($&boxes, 1, 4.25)
    if bres != 14.75 || boxes[1].f != 14.75 { << 82 }
    if boxes[0].guard != 17 || boxes[1].guard != 17 || boxes[2].guard != 17 { << 83 }
    if boxes[0].f != 23.25 || boxes[2].f != 23.25 { << 84 }

    $iarr := [17, 40, 17]
    if int_index_add($&iarr, 1, 2) != 42 || iarr[1] != 42 { << 85 }
    if iarr[0] != 17 || iarr[2] != 17 { << 86 }
    << 0
}
EOF

cat > "$tmp/run_wasm.js" <<'EOF'
const assert = require('node:assert/strict');
const fs = require('node:fs');

class ProcExit {
    constructor(code) { this.code = code; }
}

function makeWasiImports(getMem) {
    const base = {
        proc_exit(code) { throw new ProcExit(code); },
        fd_write(fd, iovs, iovsLen, nwrittenPtr) {
            const mem = new DataView(getMem().buffer);
            let total = 0;
            for (let i = 0; i < iovsLen; i++) {
                const len = mem.getUint32(iovs + i * 8 + 4, true);
                total += len;
            }
            mem.setUint32(nwrittenPtr, total, true);
            return 0;
        },
        fd_read(_fd, _iovs, _iovsLen, nreadPtr) {
            const mem = new DataView(getMem().buffer);
            mem.setUint32(nreadPtr, 0, true);
            return 0;
        },
        fd_close() { return 0; },
        fd_seek() { return 0; },
        environ_sizes_get(cntPtr, bufSzPtr) {
            const mem = new DataView(getMem().buffer);
            mem.setUint32(cntPtr, 0, true);
            mem.setUint32(bufSzPtr, 0, true);
            return 0;
        },
        environ_get() { return 0; },
        args_sizes_get(argcPtr, argvBufSzPtr) {
            const mem = new DataView(getMem().buffer);
            mem.setUint32(argcPtr, 0, true);
            mem.setUint32(argvBufSzPtr, 0, true);
            return 0;
        },
        args_get() { return 0; },
        clock_time_get(_id, _prec, outPtr) {
            const mem = new DataView(getMem().buffer);
            mem.setBigUint64(outPtr, 0n, true);
            return 0;
        },
        random_get(buf, len) {
            new Uint8Array(getMem().buffer, buf, len).fill(0x5a);
            return 0;
        },
    };
    return {
        wasi_snapshot_preview1: new Proxy(base, {
            get(target, prop) {
                return prop in target ? target[prop] : () => 0;
            },
        }),
    };
}

function loadWasm(file, wasi) {
    const bytes = fs.readFileSync(file);
    assert.ok(WebAssembly.validate(bytes), `${file}: invalid WebAssembly`);
    const mod = new WebAssembly.Module(bytes);
    let inst;
    const imports = wasi ? makeWasiImports(() => inst.exports.memory) : {};
    inst = new WebAssembly.Instance(mod, imports);
    assert.ok(inst.exports.memory, `${file}: missing memory export`);
    assert.equal(typeof inst.exports._start, 'function', `${file}: missing _start export`);
    return inst;
}

const [cmd, file, ...rest] = process.argv.slice(2);
if (cmd === 'bare-start') {
    const inst = loadWasm(file, false);
    inst.exports._start();
    console.log(`PASS bare _start ${file}`);
} else if (cmd === 'wasi-start') {
    const expected = Number(rest[0]);
    const inst = loadWasm(file, true);
    let exitCode = 0;
    try {
        inst.exports._start();
    } catch (e) {
        if (e instanceof ProcExit) exitCode = e.code;
        else throw e;
    }
    assert.equal(exitCode, expected, `${file}: _start exited with ${exitCode}, expected ${expected}`);
    console.log(`PASS wasi _start ${file} => exit ${exitCode}`);
} else if (cmd === 'wasi-call') {
    const [name, expectedStr, ...argStrs] = rest;
    const inst = loadWasm(file, true);
    assert.equal(typeof inst.exports[name], 'function', `${file}: missing export ${name}`);
    const args = argStrs.map(Number);
    const expected = Number(expectedStr);
    // Repeat calls to verify stack/frame restoration between invocations.
    for (let i = 0; i < 3; i++) {
        const got = inst.exports[name](...args);
        assert.equal(got, expected, `${file}: ${name}(${args.join(', ')}) => ${got}, expected ${expected}`);
    }
    console.log(`PASS wasi export ${name}(${args.join(', ')}) => ${expected}`);
} else {
    throw new Error(`unknown cmd: ${cmd}`);
}
EOF

builds=0
for mode in opt no-opt; do
    flags=()
    if [ "$mode" = no-opt ]; then flags=(--no-opt); fi
    echo "wasm32_smoke: $mode"

    # Freestanding wasm32 (_start, zero imports)
    for name in fold add calls; do
        "$compiler" build "$tmp/$name.xu" --target wasm32 ${flags[@]+"${flags[@]}"} -o "$tmp/${name}_bare.wasm"
        builds=$((builds + 1))
        node "$tmp/run_wasm.js" bare-start "$tmp/${name}_bare.wasm"
    done

    # WASI wasm32-wasi (_start exit codes + --wasm-export i32 ABI)
    "$compiler" build "$tmp/fold.xu" --target wasm32-wasi ${flags[@]+"${flags[@]}"} -o "$tmp/fold.wasm"
    "$compiler" build "$tmp/add.xu" --target wasm32-wasi ${flags[@]+"${flags[@]}"} -o "$tmp/add.wasm"
    "$compiler" build "$tmp/mul.xu" --target wasm32-wasi --wasm-export mul ${flags[@]+"${flags[@]}"} -o "$tmp/mul.wasm"
    "$compiler" build "$tmp/calls.xu" --target wasm32-wasi --wasm-export recur ${flags[@]+"${flags[@]}"} -o "$tmp/calls.wasm"
    "$compiler" build "$tmp/f64.xu" --target wasm32-wasi ${flags[@]+"${flags[@]}"} -o "$tmp/f64.wasm"
    "$compiler" build "$tmp/f64_rmw.xu" --target wasm32-wasi ${flags[@]+"${flags[@]}"} -o "$tmp/f64_rmw.wasm"
    builds=$((builds + 6))

    node "$tmp/run_wasm.js" wasi-start "$tmp/fold.wasm" 42
    node "$tmp/run_wasm.js" wasi-start "$tmp/add.wasm" 42
    node "$tmp/run_wasm.js" wasi-start "$tmp/mul.wasm" 0
    node "$tmp/run_wasm.js" wasi-call "$tmp/mul.wasm" mul 42 6 7
    node "$tmp/run_wasm.js" wasi-call "$tmp/mul.wasm" mul -42 -6 7
    node "$tmp/run_wasm.js" wasi-call "$tmp/mul.wasm" mul 0 0 999
    node "$tmp/run_wasm.js" wasi-start "$tmp/calls.wasm" 42
    node "$tmp/run_wasm.js" wasi-call "$tmp/calls.wasm" recur 16 3 10
    node "$tmp/run_wasm.js" wasi-call "$tmp/calls.wasm" recur -9 0 -9
    node "$tmp/run_wasm.js" wasi-start "$tmp/f64.wasm" 0
    node "$tmp/run_wasm.js" wasi-start "$tmp/f64_rmw.wasm" 0
done
echo "wasm32_smoke: PASS ($builds builds, freestanding wasm32 + WASI _start/--wasm-export + f64/RMW)"
