#!/usr/bin/env bash
# After self-host: write product `xu` for each hosted --target into
#   bin/platform/<os>-<arch>/xu
# Windows: xu.exe. Native target copies <xu> (the just-installed Gen3);
# the rest are cross-compiled with that compiler.
#
# Usage: scripts/build_platform_xu.sh <xu> [out-root]
#
# Env:
#   XU_SKIP_CROSS=1              no-op
#   XU_PLATFORM_TARGETS="a b …"  override the hosted target list
#   XU_CROSS_JOBS=<N>            max concurrent cross-target builds (auto if unset)
set -euo pipefail
cd "$(dirname "$0")/.."

if [ "${XU_SKIP_CROSS:-}" = "1" ]; then
    echo "build_platform_xu: skip (XU_SKIP_CROSS=1)"
    exit 0
fi

if [ "$#" -lt 1 ]; then
    echo "usage: scripts/build_platform_xu.sh <xu> [out-root]" >&2
    exit 1
fi

XU_INPUT=$1
OUT=${2:-bin/platform}
# Even the native-target branch below must consume a hosted product binary.
# Do not let a direct copy turn an explicitly supplied bootstrap primer into
# a platform product artifact.  Keep this resolver call in this script (rather
# than relying only on callers) because it is a public product entrypoint.
HOST_SEED_RESOLVER="$PWD/scripts/xu_host_seed.sh"
if [ ! -x "$HOST_SEED_RESOLVER" ]; then
    echo "build_platform_xu: missing hosted seed resolver: $HOST_SEED_RESOLVER" >&2
    exit 1
fi
if ! XU=$(XU_SEED="$XU_INPUT" "$HOST_SEED_RESOLVER"); then
    echo "build_platform_xu: compiler must be a hosted product seed (bootstrap is oracle-only): $XU_INPUT" >&2
    exit 1
fi
[ -x "$XU" ] || {
    echo "build_platform_xu: resolved compiler is not executable: $XU" >&2
    exit 1
}
PRODUCT_RUN="$PWD/scripts/run_product_compiler.sh"
if [ ! -x "$PRODUCT_RUN" ]; then
    echo "build_platform_xu: missing product compiler wrapper: $PRODUCT_RUN" >&2
    exit 1
fi

. ./scripts/gen1_sources.sh || {
    echo "build_platform_xu: could not load scripts/gen1_sources.sh" >&2
    exit 1
}

host_target() {
    u=$(uname -s 2>/dev/null || echo unknown)
    m=$(uname -m 2>/dev/null || echo unknown)
    os=unknown
    arch=unknown
    case "$u" in
        Darwin) os=macos ;;
        Linux) os=linux ;;
        MINGW*|MSYS*|CYGWIN*|Windows_NT) os=windows ;;
    esac
    case "$m" in
        arm64|aarch64) arch=arm64 ;;
        x86_64|amd64) arch=x64 ;;
        loongarch64) arch=loongarch64 ;;
        riscv64) arch=riscv64 ;;
    esac
    printf '%s-%s' "$os" "$arch"
}

bin_name() {
    case "$1" in
        windows-*) echo xu.exe ;;
        *) echo xu ;;
    esac
}

check_file() {
    local t=$1 f=$2
    command -v file >/dev/null 2>&1 || return 0
    local got
    got=$(file "$f")
    case "$t" in
        macos-arm64)
            # macOS file(1): "Mach-O 64-bit executable arm64"
            # Debian file(1): "Mach-O 64-bit arm64 executable"
            echo "$got" | grep -q "Mach-O" && echo "$got" | grep -qi "arm64" ;;
        macos-x64)
            echo "$got" | grep -q "Mach-O" && echo "$got" | grep -q "x86_64" ;;
        linux-arm64)
            echo "$got" | grep -Eq "ELF 64-bit LSB (pie executable|executable|shared object), ARM aarch64" ;;
        linux-x64)
            echo "$got" | grep -Eq "ELF 64-bit LSB (pie executable|executable|shared object), x86-64" ;;
        linux-loongarch64)
            echo "$got" | grep -Eq "ELF 64-bit LSB (pie executable|executable|shared object), LoongArch" ;;
        linux-riscv64)
            echo "$got" | grep -Eq "ELF 64-bit LSB (pie executable|executable|shared object), UCB RISC-V" ;;
        windows-x64)
            echo "$got" | grep -q "PE32+ executable" && echo "$got" | grep -q "x86-64" ;;
        windows-arm64)
            echo "$got" | grep -q "PE32+ executable" && echo "$got" | grep -qi "Aarch64\|ARM64\|aarch64" ;;
        *)
            return 0 ;;
    esac
}

DEFAULT_TARGETS=(
    macos-arm64
    macos-x64
    linux-arm64
    linux-x64
    linux-loongarch64
    linux-riscv64
    windows-x64
    windows-arm64
)

if [ -n "${XU_PLATFORM_TARGETS:-}" ]; then
    # shellcheck disable=SC2206
    TARGETS=($XU_PLATFORM_TARGETS)
else
    TARGETS=("${DEFAULT_TARGETS[@]}")
fi

HOST=$(host_target)
mkdir -p "$OUT"
echo "build_platform_xu: xu=$XU host=$HOST out=$OUT"

detect_ncpu() {
    local n
    n=$(sysctl -n hw.ncpu 2>/dev/null || nproc 2>/dev/null || echo 2)
    case "$n" in
        ''|*[!0-9]*|0) n=2 ;;
    esac
    printf '%s' "$n"
}

detect_mem_gib() {
    local bytes kb gib
    if command -v sysctl >/dev/null 2>&1; then
        bytes=$(sysctl -n hw.memsize 2>/dev/null || true)
        case "$bytes" in
            ''|*[!0-9]*) ;;
            *)
                gib=$((bytes / 1073741824))
                printf '%s' "$gib"
                return
                ;;
        esac
    fi
    if [ -r /proc/meminfo ]; then
        kb=$(awk '/^MemTotal:/ { print $2; exit }' /proc/meminfo 2>/dev/null || true)
        case "$kb" in
            ''|*[!0-9]*) ;;
            *)
                gib=$((kb / 1048576))
                printf '%s' "$gib"
                return
                ;;
        esac
    fi
    printf '8'
}

target_weight() {
    case "$1" in
        macos-x64|linux-arm64|linux-x64|windows-x64|windows-arm64) printf '3' ;;
        linux-loongarch64|linux-riscv64) printf '1' ;;
        *) printf '2' ;;
    esac
}

build_one_target() {
    local t=$1
    local target_t0=$SECONDS
    local dir="$OUT/$t"
    local name dest stem
    name=$(bin_name "$t")
    dest="$dir/$name"
    mkdir -p "$dir"
    echo "=== $dest  (--target $t) ==="
    rm -f "$dir/xu" "$dir/xu.exe"
    if [ "$t" = "$HOST" ]; then
        cp "$XU" "$dest"
        chmod +x "$dest"
        echo "build_platform_xu: copied native $XU"
    else
        stem="$dir/xu"
        # bash word-splits GEN1_SRCS; do not quote
        # shellcheck disable=SC2086
        # Keep cross-target product compilation on the same hermetic source
        # and package environment as the sibling-tool recipes.  The target is
        # explicit here; the wrapper clears ambient XUOS/XUARCH overrides.
        if ! "$PRODUCT_RUN" "$XU" build $GEN1_SRCS --target "$t" -o "$stem"; then
            echo "build_platform_xu: FAIL compile $t" >&2
            return 1
        fi
        if [ -f "$stem.exe" ]; then
            if [ "$dest" != "$stem.exe" ]; then
                mv -f "$stem.exe" "$dest"
            fi
        elif [ ! -f "$dest" ]; then
            echo "build_platform_xu: missing output for $t" >&2
            ls -la "$dir" >&2 || true
            return 1
        fi
        chmod +x "$dest" 2>/dev/null || true
    fi
    if [ ! -f "$dest" ]; then
        echo "build_platform_xu: missing $dest" >&2
        return 1
    fi
    ls -la "$dest"
    if command -v file >/dev/null 2>&1; then
        file "$dest"
    fi
    if ! check_file "$t" "$dest"; then
        echo "build_platform_xu: FAIL file(1) for $t" >&2
        return 1
    fi
    local target_dt=$((SECONDS - target_t0))
    echo "build_platform_xu: $t done (${target_dt}s)"
    return 0
}

CROSS_T0=$SECONDS
TARGET_TIMINGS=""
fail=0
N_TARGETS=${#TARGETS[@]}
TARGET_DT=()
TARGET_RC=()
CROSS_IDXS=()
for idx in "${!TARGETS[@]}"; do
    TARGET_DT[$idx]=0
    TARGET_RC[$idx]=0
    t="${TARGETS[$idx]}"
    if [ "$t" = "$HOST" ]; then
        t0=$SECONDS
        if ! build_one_target "$t"; then
            TARGET_RC[$idx]=1
            fail=1
        fi
        TARGET_DT[$idx]=$((SECONDS - t0))
    else
        CROSS_IDXS+=("$idx")
    fi
done

N_CROSS=${#CROSS_IDXS[@]}
NCPU=$(detect_ncpu)
MEM_GIB=$(detect_mem_gib)
if [ -n "${XU_CROSS_JOBS:-}" ]; then
    case "$XU_CROSS_JOBS" in
        ''|*[!0-9]*)
            echo "build_platform_xu: invalid XU_CROSS_JOBS=$XU_CROSS_JOBS" >&2
            exit 1
            ;;
    esac
    CROSS_JOBS=$XU_CROSS_JOBS
else
    if [ "$MEM_GIB" -ge 15 ] && [ "$NCPU" -ge 4 ]; then
        CROSS_JOBS=3
    elif [ "$MEM_GIB" -ge 8 ] && [ "$NCPU" -ge 2 ]; then
        CROSS_JOBS=2
    else
        CROSS_JOBS=1
    fi
fi
if [ "$CROSS_JOBS" -lt 1 ]; then CROSS_JOBS=1; fi
if [ "$N_CROSS" -gt 0 ] && [ "$CROSS_JOBS" -gt "$N_CROSS" ]; then CROSS_JOBS=$N_CROSS; fi

if [ "$N_CROSS" -gt 0 ]; then
    # LPT ordering: heavy 64-bit targets first, light targets last.
    SCHED_IDXS=()
    for w in 3 2 1; do
        for idx in "${CROSS_IDXS[@]}"; do
            if [ "$(target_weight "${TARGETS[$idx]}")" = "$w" ]; then
                SCHED_IDXS+=("$idx")
            fi
        done
    done
    if [ "$CROSS_JOBS" -eq 1 ]; then
        for idx in "${SCHED_IDXS[@]}"; do
            t="${TARGETS[$idx]}"
            t0=$SECONDS
            if ! build_one_target "$t"; then
                TARGET_RC[$idx]=1
                fail=1
            fi
            TARGET_DT[$idx]=$((SECONDS - t0))
        done
    else
        # Bound per-compiler internal threads when multiple cross builds run together.
        if [ -z "${XU_JOBS:-}" ]; then
            CHILD_JOBS=$((NCPU / CROSS_JOBS))
            if [ "$CHILD_JOBS" -gt 2 ]; then CHILD_JOBS=2; fi
            if [ "$CHILD_JOBS" -lt 1 ]; then CHILD_JOBS=1; fi
            export XU_JOBS="$CHILD_JOBS"
        fi
        WORK_DIR=$(mktemp -d "${TMPDIR:-/tmp}/xu_cross_pool.XXXXXX")
        trap 'rm -rf "$WORK_DIR"' EXIT
        echo "build_platform_xu: scheduling $N_CROSS cross targets with jobs=$CROSS_JOBS (cpu=$NCPU mem=${MEM_GIB}GiB child_xu_jobs=${XU_JOBS:-auto})"
        WORKER_PIDS=()
        w=0
        while [ "$w" -lt "$CROSS_JOBS" ]; do
            (
                for idx in "${SCHED_IDXS[@]}"; do
                    if mkdir "$WORK_DIR/claim.$idx" 2>/dev/null; then
                        t="${TARGETS[$idx]}"
                        t0=$SECONDS
                        rc=0
                        if ! build_one_target "$t" >"$WORK_DIR/log.$idx" 2>&1; then
                            rc=1
                        fi
                        dt=$((SECONDS - t0))
                        printf '%s\n' "$dt" >"$WORK_DIR/dt.$idx"
                        printf '%s\n' "$rc" >"$WORK_DIR/rc.$idx"
                    fi
                done
            ) &
            WORKER_PIDS+=("$!")
            w=$((w + 1))
        done
        for wp in "${WORKER_PIDS[@]}"; do
            wait "$wp" || true
        done
        for idx in "${CROSS_IDXS[@]}"; do
            if [ -f "$WORK_DIR/log.$idx" ]; then
                cat "$WORK_DIR/log.$idx"
            fi
            if [ -f "$WORK_DIR/dt.$idx" ]; then
                TARGET_DT[$idx]=$(cat "$WORK_DIR/dt.$idx")
            fi
            if [ -f "$WORK_DIR/rc.$idx" ]; then
                rc=$(cat "$WORK_DIR/rc.$idx")
            else
                rc=1
            fi
            TARGET_RC[$idx]=$rc
            if [ "$rc" != 0 ]; then
                fail=1
            fi
        done
        rm -rf "$WORK_DIR"
        trap - EXIT
    fi
fi

for idx in "${!TARGETS[@]}"; do
    TARGET_TIMINGS="${TARGET_TIMINGS} ${TARGETS[$idx]}=${TARGET_DT[$idx]}s"
done

if [ "$fail" != 0 ]; then
    echo "build_platform_xu: FAIL" >&2
    exit 1
fi
echo "build_platform_xu: timings total=$((SECONDS - CROSS_T0))s (jobs=$CROSS_JOBS)${TARGET_TIMINGS}"
echo "build_platform_xu: done → $OUT/"
ls -la "$OUT"
for t in "${TARGETS[@]}"; do
    ls -la "$OUT/$t"/xu "$OUT/$t"/xu.exe 2>/dev/null || true
done
