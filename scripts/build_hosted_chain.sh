#!/usr/bin/env bash
# Hosted self-host chain: seed → gen1 → gen2 (warm-up) → gen3.
# If gen2 == gen3, install gen3; otherwise build gen4 and require gen3 == gen4.
# No cargo to compile the compiler.
# After install: sibling tools, then cross product xu into
# bin/platform/<os>-<arch>/ (XU_SKIP_CROSS=1 to skip).
#
# Usage: scripts/build_hosted_chain.sh [--candidate-only] <seed-xu> [dest-xu]
#
# The seed is resolved through the shared hosted product policy.
set -euo pipefail
cd "$(dirname "$0")/.."
ROOT=$(pwd -P)
CHAIN_T0=$SECONDS
T_BOUNDARY=0
T_GEN1=0
T_GEN2=0
T_GEN3=0
T_GEN4=0
T_INSTALL=0
T_TOOLS=0
T_CROSS=0
export XU_ROOT="$ROOT"
python3 scripts/check_module_paths.py

CANDIDATE_ONLY=0
if [ "${1:-}" = --candidate-only ]; then
    CANDIDATE_ONLY=1
    shift
fi
if [ "$#" -lt 1 ]; then
    echo "usage: scripts/build_hosted_chain.sh [--candidate-only] <seed-xu> [dest-xu]" >&2
    exit 1
fi

SEED_INPUT=$1
HOST_IS_WINDOWS=0
case "$(uname -s)" in MINGW*|MSYS*|CYGWIN*|Windows_NT) HOST_IS_WINDOWS=1 ;; esac
if [ "${OS:-}" = "Windows_NT" ]; then HOST_IS_WINDOWS=1; fi
if [ "$HOST_IS_WINDOWS" = 1 ]; then
    CHAIN_BIN_EXT=".exe"
else
    CHAIN_BIN_EXT=""
fi

DEST=${2:-bin/xu$CHAIN_BIN_EXT}
if [ "$CANDIDATE_ONLY" = 1 ] && [ "$#" -lt 2 ]; then
    echo "build_hosted_chain: --candidate-only requires an explicit artifact destination" >&2
    exit 1
fi
SEED_LANE=product
# Reuse the single seed policy implementation.  XU_SEED is scoped to this
# child invocation; the caller's environment remains untouched after exit.
if ! SEED=$(XU_SEED="$SEED_INPUT" ./scripts/xu_host_seed.sh); then
    echo "build_hosted_chain: seed rejected by hosted boundary: $SEED_INPUT" >&2
    exit 1
fi

. ./scripts/gen1_sources.sh

tmp=$(mktemp -d "${TMPDIR:-/tmp}/xu-hosted-chain.XXXXXX")
KEEP_FAILURES=${HOSTED_CHAIN_KEEP_FAILURES:-0}
FAILED_STAGE=""
cleanup() {
    local rc=$?
    if [ "$rc" -ne 0 ]; then
        echo "build_hosted_chain: chain BLOCKED lane=$SEED_LANE stage=${FAILED_STAGE:-unknown} exit=$rc" >&2
        if [ "$KEEP_FAILURES" = 1 ]; then
            echo "build_hosted_chain: preserved failure artifacts in $tmp" >&2
        else
            python3 -c "import shutil, sys; shutil.rmtree(sys.argv[1], ignore_errors=True)" "$tmp"
        fi
    else
        python3 -c "import shutil, sys; shutil.rmtree(sys.argv[1], ignore_errors=True)" "$tmp"
    fi
    # EXIT traps must not turn a failing compiler hop into a successful chain.
    return "$rc"
}
trap cleanup EXIT

# A compiler process can load additional source roots through XUPATH and
# `require:` packages through XU_CACHE.  Those ambient values are outside the
# self-host contract and make Gen1/Gen2/Gen3/Gen4 non-reproducible (or let a local
# checkout inject shadow sources).  Build with a deterministic, empty search
# root and an isolated package cache instead.  XUOS/XUARCH are also cleared:
# the hosted chain must produce a runnable compiler for this host; cross
# targets are built explicitly by build_platform_xu.sh afterwards.
export LC_ALL=C
export XUPATH=""
native_path() {
    if command -v cygpath >/dev/null 2>&1; then
        cygpath -m "$1"
    else
        printf '%s\n' "$1"
    fi
}
SEED="$(native_path "$SEED")"
export XU_STDLIB_ROOT="$(native_path "$ROOT/src")"
export XU_CACHE="$tmp/xu-cache"
# Keep legacy hosted binaries that still fall back from XU_CACHE to HOME from
# seeing the developer's package tree.  This also makes `require:` failures
# deterministic instead of accidentally succeeding from ~/.xu/pkg.
export HOME="$tmp/home"
export USERPROFILE="$HOME"
mkdir -p "$XU_CACHE" "$HOME" "$tmp/empty_xupath"
export XUPATH="$(native_path "$tmp/empty_xupath")"
export XU_CACHE="$(native_path "$XU_CACHE")"
export HOME="$(native_path "$HOME")"
export USERPROFILE="$HOME"
tmp_native=$(native_path "$tmp")
unset XUOS XUARCH XU_BOOT_EXTRA XU_HEAP_STATS XU_SEED XU_ROOT

# Keep the product chain on the compiler's versioned defaults.  The explicit
# acceptance profile is available for deterministic vreg/SSA gates and must
# be selected by the caller; every hosted hop uses exactly the same arguments
# so a fixed-point comparison cannot mix profiles.  Gen2 is a deliberate
# warm-up: an older seed can expose a one-time lowering/optimization
# transition.  Confirm Gen2→Gen3 first; a transition needs Gen3→Gen4 confirmation.
HOSTED_PROFILE=${HOSTED_PROFILE:-product}
case "$HOSTED_PROFILE" in
    product)
        HOSTED_ARGS=()
        ;;
    acceptance)
        HOSTED_ARGS=(--ra=1)
        ;;
    *)
        echo "build_hosted_chain: unknown HOSTED_PROFILE=$HOSTED_PROFILE (want product or acceptance)" >&2
        exit 1
        ;;
esac

# Keep release evidence machine-readable.  The chain removes its temporary
# binaries on success, so the sidecar written after installation below binds
# the installed candidate to the source closure, profile, target and stage
# hashes.
sha256_file() {
    if command -v shasum >/dev/null 2>&1; then
        shasum -a 256 "$1" | awk '{print $1}'
        return
    fi
    if command -v sha256sum >/dev/null 2>&1; then
        sha256sum "$1" | awk '{print $1}'
        return
    fi
    echo "build_hosted_chain: no SHA-256 utility (need shasum or sha256sum)" >&2
    return 1
}

# Canonicalize the destination before enforcing candidate isolation.
canonical_path() {
    if command -v realpath >/dev/null 2>&1; then
        # BSD realpath may require the final component to exist.  Try it
        # first, then fall through to Python for a not-yet-created DEST.
        if resolved=$(realpath "$1" 2>/dev/null); then
            printf '%s\n' "$resolved"
            return 0
        fi
    fi
    if command -v python3 >/dev/null 2>&1; then
        python3 - "$1" <<'PY'
import os
import sys

print(os.path.realpath(sys.argv[1]))
PY
        return
    fi
    echo "build_hosted_chain: cannot canonicalize destination (need realpath or python3)" >&2
    return 1
}

dest_abs=$(canonical_path "$DEST") || exit 1

if [ "$CANDIDATE_ONLY" = 1 ]; then
    case "$dest_abs" in
        "$ROOT/bin"|"$ROOT/bin"/*|"$ROOT/developer/bin"|"$ROOT/developer/bin"/*)
            echo "build_hosted_chain: candidate destination must be outside product directories" >&2
            exit 1 ;;
    esac
fi

is_product_destination() {
    case "$1" in
        "$ROOT/bin/xu"|"$ROOT/bin/xu."*|"$ROOT/bin/xu.exe"|\
        "$ROOT/developer/bin/xu."*|"$ROOT/developer/bin/xu."*.exe)
            return 0 ;;
        *)
            return 1 ;;
    esac
}

pick_bin() {
    base="${1%.*}"
    if [ "$HOST_IS_WINDOWS" = 1 ]; then
        if [ -f "${base}.exe" ]; then
            echo "${base}.exe"
            return 0
        fi
        if [ -f "${1}.exe" ]; then
            echo "${1}.exe"
            return 0
        fi
    fi
    if [ -x "$1" ]; then
        if [ "$(uname -s)" = "Darwin" ] && [ "$(uname -m)" = "arm64" ]; then
            codesign --force --sign - --identifier xu-selfhost "$1" >/dev/null 2>&1
        fi
        echo "$1"
        return 0
    fi
    if [ -x "${1}.exe" ]; then
        echo "${1}.exe"
        return 0
    fi
    echo "build_hosted_chain: missing $1 after compile" >&2
    ls -la "$(dirname "$1")" >&2 || true
    exit 1
}

echo "build_hosted_chain: lane=product (hosted seed)"
echo "build_hosted_chain: seed=$SEED"
echo "build_hosted_chain: hosted_profile=$HOSTED_PROFILE"
cat >"$tmp/provenance.env" <<EOF
lane=$SEED_LANE
seed=$SEED
hosted_profile=$HOSTED_PROFILE
source_seed_count=$(printf '%s\n' $GEN1_SRCS | wc -w | tr -d ' ')
EOF

# Obtain the exact source-manifest hashes used by the strict boundary checker.
# A hosted chain without this information is still useful for diagnosis, but
# it must not be reported as release evidence.
BOUNDARY_JSON="$tmp/boundary.json"
SOURCE_MANIFEST_STATUS="UNAVAILABLE"
SOURCE_SEED_SHA256="unknown"
SOURCE_CLOSURE_SHA256="unknown"
SOURCE_SEED_FILES="unknown"
SOURCE_CLOSURE_FILES="unknown"
REPO_HEAD="unknown"
STAGE_T0=$SECONDS
if command -v python3 >/dev/null 2>&1; then
    if python3 scripts/check_bootstrap_xu_boundary.py --strict-freeze --json >"$BOUNDARY_JSON"; then
        MANIFEST_INFO=$(python3 - "$BOUNDARY_JSON" <<'PY'
import json, sys
with open(sys.argv[1], encoding="utf-8") as fh:
    report = json.load(fh)
source = report.get("source_manifest", {})
print("|".join([
    "PASS" if source.get("complete") else "INCOMPLETE",
    str(source.get("seed_sha256", "unknown")),
    str(source.get("closure_sha256", "unknown")),
    str(source.get("seed_files", "unknown")),
    str(source.get("closure_files", "unknown")),
    str(report.get("repo_head", "unknown")),
]))
PY
        )
        IFS='|' read -r SOURCE_MANIFEST_STATUS SOURCE_SEED_SHA256 \
            SOURCE_CLOSURE_SHA256 SOURCE_SEED_FILES SOURCE_CLOSURE_FILES \
            REPO_HEAD <<EOF
$MANIFEST_INFO
EOF
    fi
fi
if [ "$SOURCE_MANIFEST_STATUS" != "PASS" ]; then
    echo "build_hosted_chain: source manifest unavailable/incomplete; refusing release chain" >&2
    exit 1
fi
T_BOUNDARY=$((SECONDS - STAGE_T0))

STAGE_T0=$SECONDS
FAILED_STAGE="seed_to_gen1"
# Adapt the published seed privately; provenance still identifies the original.
ORIGINAL_SEED=$SEED
SEED=$(python3 scripts/seed_phase_c_bridge.py --seed "$(native_path "$SEED")" --destination "$tmp/phase-c-seed")
SEED=$(native_path "$SEED")
SEED_SYNTAX_BRIDGE=none
BRIDGE_SYNTAX_SEED_SHA256=SKIPPED
if [ "$SEED" != "$ORIGINAL_SEED" ]; then
    SEED_SYNTAX_BRIDGE=phase_c_driver_anchor_v1
    BRIDGE_SYNTAX_SEED_SHA256=$(sha256_file "$SEED")
fi
# Every hop builds the original source and manifest with the same profile.
SEED_MANIFEST_BRIDGE=none
BRIDGE_SOCKET_SHA256=SKIPPED
BRIDGE_EXEC_SHA256=SKIPPED
BRIDGE_SEED_SHA256=SKIPPED
BRIDGE_CONST_SOURCE_SHA256=SKIPPED
BRIDGE_MATH_SOURCE_SHA256=SKIPPED
BRIDGE_ERROR_SYNTAX_SOURCE_SHA256=SKIPPED
BRIDGE_SIDE_TABLE_SOURCE_SHA256=SKIPPED
# shellcheck disable=SC2086
set +u
if "$SEED" build "${HOSTED_ARGS[@]}" $GEN1_SRCS -o "$tmp_native/gen1$CHAIN_BIN_EXT" >"$tmp/seed-build.log" 2>&1; then
    seed_build_rc=0
else
    seed_build_rc=$?
fi
set -u
cat "$tmp/seed-build.log"
if [ "$seed_build_rc" -ne 0 ] && grep -q "checker side-table index limit exceeded" "$tmp/seed-build.log"; then
    FAILED_STAGE="side_table_seed_bridge"
    set +u
    python3 scripts/seed_side_table_bridge.py --seed "$ORIGINAL_SEED" --compiler "$SEED" \
        --destination "$tmp/side-table-bridge" \
        --output "$tmp_native/side-table-bootstrap$CHAIN_BIN_EXT" -- "${HOSTED_ARGS[@]}"
    set -u
    BRIDGE_SEED=$(pick_bin "$tmp/side-table-bootstrap$CHAIN_BIN_EXT")
    BRIDGE_SEED_SHA256=$(sha256_file "$BRIDGE_SEED")
    BRIDGE_SIDE_TABLE_SOURCE_SHA256=$(cat "$tmp/side-table-bridge/source.sha256")
    if [ "$SEED_MANIFEST_BRIDGE" = none ]; then
        SEED_MANIFEST_BRIDGE=side_table_limit_v1
    else
        SEED_MANIFEST_BRIDGE="${SEED_MANIFEST_BRIDGE}+side_table_limit_v1"
    fi
    FAILED_STAGE="bridged_seed_to_gen1"
    # This transition compiler is disposable and never installed; restart Gen1
    # against the complete, unchanged source tree.
    set +u
    if "$BRIDGE_SEED" build "${HOSTED_ARGS[@]}" $GEN1_SRCS -o "$tmp_native/gen1$CHAIN_BIN_EXT" >"$tmp/side-table-build.log" 2>&1; then
        seed_build_rc=0
    else
        seed_build_rc=$?
    fi
    set -u
    cat "$tmp/side-table-build.log"
    cp "$tmp/side-table-build.log" "$tmp/seed-build.log"
    SEED=$BRIDGE_SEED
fi
if [ "$seed_build_rc" -ne 0 ] && grep -Eq "error: expected expression, found 'gt'|atomic_(load|store|add|cas) expects" "$tmp/seed-build.log"; then
    FAILED_STAGE="error_syntax_seed_bridge"
    set +u
    python3 scripts/seed_error_syntax_bridge.py --seed "$SEED" --source "$ROOT" \
        --destination "$tmp/error-syntax-bridge" \
        --output "$tmp_native/error-syntax-bootstrap$CHAIN_BIN_EXT" -- "${HOSTED_ARGS[@]}"
    set -u
    BRIDGE_SEED=$(pick_bin "$tmp/error-syntax-bootstrap$CHAIN_BIN_EXT")
    BRIDGE_SEED_SHA256=$(sha256_file "$BRIDGE_SEED")
    BRIDGE_ERROR_SYNTAX_SOURCE_SHA256=$(cat "$tmp/error-syntax-bridge/source.sha256")
    SEED_MANIFEST_BRIDGE=error_syntax_v1
    FAILED_STAGE="bridged_seed_to_gen1"
    # This transition compiler is disposable and never installed; restart Gen1
    # against the complete, unchanged source tree.
    set +u
    if "$BRIDGE_SEED" build "${HOSTED_ARGS[@]}" $GEN1_SRCS -o "$tmp_native/gen1$CHAIN_BIN_EXT" >"$tmp/error-syntax-build.log" 2>&1; then
        seed_build_rc=0
    else
        seed_build_rc=$?
    fi
    set -u
    cat "$tmp/error-syntax-build.log"
    cp "$tmp/error-syntax-build.log" "$tmp/seed-build.log"
    SEED=$BRIDGE_SEED
fi
if [ "$seed_build_rc" -ne 0 ] && grep -Eq "const '[A-Z_][A-Z0-9_]*' must be snake_case" "$tmp/seed-build.log"; then
    FAILED_STAGE="const_naming_seed_bridge"
    set +u
    python3 scripts/seed_const_bridge.py --seed "$SEED" \
        --destination "$tmp/const-bridge" --output "$tmp_native/const-bootstrap$CHAIN_BIN_EXT" -- "${HOSTED_ARGS[@]}"
    set -u
    BRIDGE_SEED=$(pick_bin "$tmp/const-bootstrap$CHAIN_BIN_EXT")
    BRIDGE_SEED_SHA256=$(sha256_file "$BRIDGE_SEED")
    BRIDGE_CONST_SOURCE_SHA256=$(cat "$tmp/const-bridge/source.sha256")
    SEED_MANIFEST_BRIDGE=const_naming_v1
    FAILED_STAGE="bridged_seed_to_gen1"
    # The transition artifact is not counted as Gen1 and is never installed.
    set +u
    if "$BRIDGE_SEED" build "${HOSTED_ARGS[@]}" $GEN1_SRCS -o "$tmp_native/gen1$CHAIN_BIN_EXT" >"$tmp/const-build.log" 2>&1; then
        seed_build_rc=0
    else
        seed_build_rc=$?
    fi
    set -u
    cat "$tmp/const-build.log"
    cp "$tmp/const-build.log" "$tmp/seed-build.log"
    # The naming transition can still predate the exec ABI. Compose only
    # recognized transitions, retaining the original seed's provenance.
    SEED=$BRIDGE_SEED
fi
if [ "$seed_build_rc" -ne 0 ] && grep -Eq "runtime/core/[^:]+:[0-9]+:[0-9]+: error: undefined name 'rt_(load|store|addr|syscall|globals)'" "$tmp/seed-build.log"; then
    # The frozen frontend cannot preflight source-backed runtime primitives.
    # Compile a disposable current compiler with the original SDK's math and string storage,
    # then restart Gen1 on the full original closure. Never skip the gate.
    FAILED_STAGE="math_runtime_seed_bridge"
    set +u
    python3 scripts/seed_stdlib_bridge.py --seed "$ORIGINAL_SEED" --compiler "$SEED" \
        --source "$ROOT" --destination "$tmp/math-bridge" \
        --output "$tmp_native/math-bootstrap$CHAIN_BIN_EXT" -- "${HOSTED_ARGS[@]}"
    set -u
    BRIDGE_SEED=$(pick_bin "$tmp/math-bootstrap$CHAIN_BIN_EXT")
    BRIDGE_SEED_SHA256=$(sha256_file "$BRIDGE_SEED")
    BRIDGE_MATH_SOURCE_SHA256=$(cat "$tmp/math-bridge/source.sha256")
    if [ "$SEED_MANIFEST_BRIDGE" = none ]; then
        SEED_MANIFEST_BRIDGE=math_runtime_v1
    else
        SEED_MANIFEST_BRIDGE="${SEED_MANIFEST_BRIDGE}+math_runtime_v1"
    fi
    FAILED_STAGE="bridged_seed_to_gen1"
    set +u
    if "$BRIDGE_SEED" build "${HOSTED_ARGS[@]}" $GEN1_SRCS -o "$tmp_native/gen1$CHAIN_BIN_EXT" >"$tmp/math-build.log" 2>&1; then
        seed_build_rc=0
    else
        seed_build_rc=$?
    fi
    set -u
    cat "$tmp/math-build.log"
    cp "$tmp/math-build.log" "$tmp/seed-build.log"
    SEED=$BRIDGE_SEED
fi
if [ "$seed_build_rc" -ne 0 ] && grep -q "os_exec takes exactly 3 arguments" "$tmp/seed-build.log"; then
    # The old SDK cannot check the optional cancellation arguments in the
    # compiler's stdlib dependency. This private transition keeps the compiler
    # on its existing non-context exec path, then restarts Gen1 on full source.
    FAILED_STAGE="exec_seed_bridge"
    python3 - "$ROOT/src" "$tmp/exec-bridge-src" <<'PY_EXEC_BRIDGE'
from pathlib import Path
import shutil
import sys

source, destination = map(Path, sys.argv[1:])
shutil.copytree(source, destination)
wrapper = destination / 'os/exec/mod.xu'
text = wrapper.read_text(encoding='utf-8')
call = 'os_exec(path, blob, redir, done, deadline_ns)'
if text.count(call) != 1:
    raise SystemExit('unsupported exec cancellation wrapper; refusing seed bridge')
wrapper.write_text(text.replace(call, 'os_exec(path, blob, redir)'), encoding='utf-8')
PY_EXEC_BRIDGE
    BRIDGE_EXEC_SHA256=$(sha256_file "$tmp/exec-bridge-src/os/exec/mod.xu")
    set +u
    XU_STDLIB_ROOT="$(native_path "$tmp/exec-bridge-src")" \
        "$SEED" build "${HOSTED_ARGS[@]}" $GEN1_SRCS -o "$tmp_native/exec-bootstrap$CHAIN_BIN_EXT"
    set -u
    BRIDGE_SEED=$(pick_bin "$tmp/exec-bootstrap$CHAIN_BIN_EXT")
    BRIDGE_SEED_SHA256=$(sha256_file "$BRIDGE_SEED")
    if [ "$SEED_MANIFEST_BRIDGE" = none ]; then
        SEED_MANIFEST_BRIDGE=exec_cancellation_v1
    else
        SEED_MANIFEST_BRIDGE="${SEED_MANIFEST_BRIDGE}+exec_cancellation_v1"
    fi
    FAILED_STAGE="bridged_seed_to_gen1"
    set +u
    "$BRIDGE_SEED" build "${HOSTED_ARGS[@]}" $GEN1_SRCS -o "$tmp_native/gen1$CHAIN_BIN_EXT"
    set -u
elif [ "$seed_build_rc" -ne 0 ]; then
    # Older hosted SDKs cannot type-check wrappers for newer intrinsics.
    # Build a disposable compiler with compatibility wrappers, then restart
    # Gen1 on the complete original source. The bridge is not a product
    # generation and does not handle unrelated compiler failures.
    if ! grep -Eq "undefined name 'sys_(socket_(poll|wait)|fd_peek_read|setsockopt|getsockname|getpeername|shutdown)'" "$tmp/seed-build.log"; then
        exit "$seed_build_rc"
    fi
    FAILED_STAGE="socket_seed_bridge"
    echo "build_hosted_chain: bootstrapping hosted socket support for the older seed"
    python3 - "$ROOT/src" "$tmp/seed-bridge-src" <<'PY_BRIDGE'
from pathlib import Path
import re
import shutil
import sys

source, destination = map(Path, sys.argv[1:])
shutil.copytree(source, destination)
socket = destination / 'os/socket.xu'
text = socket.read_text(encoding="utf-8")
# A seed can type-check the full stdlib closure without calling these
# operations during self-hosting. Retain their signatures in the private
# source tree so callers still check. Gen1 uses the original implementations.
text, stubbed = re.subn(
    r'^((?:pub fn )(?:socket_poll|socket_wait|socket_wait_read|fd_wait_read|setsockopt|setsockopt_int|getsockname|getpeername|shutdown)\([^\n]*\) (?:int|string) \{)\n.*?^\}\n',
    lambda match: match[1] + '\n    >> errors.new("os: socket operation unavailable to the bootstrap seed")\n}\n',
    text, flags=re.MULTILINE | re.DOTALL,
)
if stubbed != 9:
    raise SystemExit('unsupported socket wrapper layout; refusing seed bridge')
socket.write_text(text, encoding="utf-8")
PY_BRIDGE
    BRIDGE_SOCKET_SHA256=$(sha256_file "$tmp/seed-bridge-src/os/socket.xu")
    # shellcheck disable=SC2086
    set +u
    if XU_STDLIB_ROOT="$(native_path "$tmp/seed-bridge-src")" \
        "$SEED" build "${HOSTED_ARGS[@]}" $GEN1_SRCS -o "$tmp_native/socket-poll-bootstrap$CHAIN_BIN_EXT" >"$tmp/socket-build.log" 2>&1; then
        socket_build_rc=0
    else
        socket_build_rc=$?
    fi
    set -u
    cat "$tmp/socket-build.log"
    if [ "$socket_build_rc" -ne 0 ] && grep -q "os_exec takes exactly 3 arguments" "$tmp/socket-build.log"; then
        FAILED_STAGE="exec_seed_bridge"
        python3 - "$tmp/seed-bridge-src" <<'PY_SOCKET_EXEC_BRIDGE'
from pathlib import Path
import sys

destination = Path(sys.argv[1])
wrapper = destination / 'os/exec/mod.xu'
text = wrapper.read_text(encoding='utf-8')
call = 'os_exec(path, blob, redir, done, deadline_ns)'
if text.count(call) != 1:
    raise SystemExit('unsupported exec cancellation wrapper; refusing seed bridge')
wrapper.write_text(text.replace(call, 'os_exec(path, blob, redir)'), encoding='utf-8')
PY_SOCKET_EXEC_BRIDGE
        BRIDGE_EXEC_SHA256=$(sha256_file "$tmp/seed-bridge-src/os/exec/mod.xu")
        # shellcheck disable=SC2086
        set +u
        XU_STDLIB_ROOT="$(native_path "$tmp/seed-bridge-src")" \
            "$SEED" build "${HOSTED_ARGS[@]}" $GEN1_SRCS -o "$tmp_native/socket-poll-bootstrap$CHAIN_BIN_EXT"
        set -u
        if [ "$SEED_MANIFEST_BRIDGE" = none ]; then
            SEED_MANIFEST_BRIDGE=socket_wrappers_v3+exec_cancellation_v1
        else
            SEED_MANIFEST_BRIDGE="${SEED_MANIFEST_BRIDGE}+socket_wrappers_v3+exec_cancellation_v1"
        fi
    elif [ "$socket_build_rc" -ne 0 ]; then
        exit "$socket_build_rc"
    else
        if [ "$SEED_MANIFEST_BRIDGE" = none ]; then
            SEED_MANIFEST_BRIDGE=socket_wrappers_v3
        else
            SEED_MANIFEST_BRIDGE="${SEED_MANIFEST_BRIDGE}+socket_wrappers_v3"
        fi
    fi
    BRIDGE_SEED=$(pick_bin "$tmp/socket-poll-bootstrap$CHAIN_BIN_EXT")
    BRIDGE_SEED_SHA256=$(sha256_file "$BRIDGE_SEED")
    FAILED_STAGE="bridged_seed_to_gen1"
    # shellcheck disable=SC2086
    set +u
    "$BRIDGE_SEED" build "${HOSTED_ARGS[@]}" $GEN1_SRCS -o "$tmp_native/gen1$CHAIN_BIN_EXT"
    set -u
fi
export XU_STDLIB_ROOT="$(native_path "$ROOT/src")"
G1=$(pick_bin "$tmp/gen1$CHAIN_BIN_EXT")
T_GEN1=$((SECONDS - STAGE_T0))
echo "build_hosted_chain: gen1=$G1"
echo "build_hosted_chain: stage gen1 done (${T_GEN1}s)"
# shellcheck disable=SC2086
STAGE_T0=$SECONDS
FAILED_STAGE="gen1_to_gen2"
set +u
"$G1" build "${HOSTED_ARGS[@]}" $GEN1_SRCS -o "$tmp_native/gen2$CHAIN_BIN_EXT"
set -u
G2=$(pick_bin "$tmp/gen2$CHAIN_BIN_EXT")
T_GEN2=$((SECONDS - STAGE_T0))
echo "build_hosted_chain: gen2=$G2"
echo "build_hosted_chain: stage gen2 done (${T_GEN2}s)"
# shellcheck disable=SC2086
STAGE_T0=$SECONDS
FAILED_STAGE="gen2_to_gen3"
set +u
"$G2" build "${HOSTED_ARGS[@]}" $GEN1_SRCS -o "$tmp_native/gen3$CHAIN_BIN_EXT"
set -u
G3=$(pick_bin "$tmp/gen3$CHAIN_BIN_EXT")
T_GEN3=$((SECONDS - STAGE_T0))
echo "build_hosted_chain: gen3=$G3"
echo "build_hosted_chain: stage gen3 done (${T_GEN3}s)"
FAILED_STAGE="fixed_point_cmp"
CONFIRMED="$G3"
CONFIRMED_GENERATION=3
FIXED_POINT_PAIR=gen2_gen3
GEN2_GEN3_CMP=PASS
GEN3_GEN4_CMP=SKIPPED
if cmp -s "$G2" "$G3"; then
    echo "build_hosted_chain: fixed point confirmed (Gen2 == Gen3); skipping Gen4"
else
    echo "build_hosted_chain: warmup transition recorded (Gen2 != Gen3; release check is Gen3 == Gen4)"
    GEN2_GEN3_CMP=DIFFERENT
    STAGE_T0=$SECONDS
    FAILED_STAGE="gen3_to_gen4"
    set +u
    "$G3" build "${HOSTED_ARGS[@]}" $GEN1_SRCS -o "$tmp_native/gen4$CHAIN_BIN_EXT"
    set -u
    G4=$(pick_bin "$tmp/gen4$CHAIN_BIN_EXT")
    T_GEN4=$((SECONDS - STAGE_T0))
    echo "build_hosted_chain: gen4=$G4"
    echo "build_hosted_chain: stage gen4 done (${T_GEN4}s)"
    FAILED_STAGE="fixed_point_cmp"
    cmp "$G3" "$G4"
    CONFIRMED="$G4"
    CONFIRMED_GENERATION=4
    FIXED_POINT_PAIR=gen3_gen4
    GEN3_GEN4_CMP=PASS
fi

STAGE_T0=$SECONDS
# Capture the actual compared generations. Never claim a skipped Gen4 exists.
SEED_SHA256=$(sha256_file "$ORIGINAL_SEED")
GEN1_SHA256=$(sha256_file "$G1")
GEN2_SHA256=$(sha256_file "$G2")
GEN3_SHA256=$(sha256_file "$G3")
if GEN3_SIZE=$(stat -f '%z' "$G3" 2>/dev/null); then :; else GEN3_SIZE=$(stat -c '%s' "$G3"); fi
GEN4_SHA256=SKIPPED
GEN4_SIZE=SKIPPED
if [ "$CONFIRMED_GENERATION" = 4 ]; then
    GEN4_SHA256=$(sha256_file "$G4")
    if GEN4_SIZE=$(stat -f '%z' "$G4" 2>/dev/null); then :; else GEN4_SIZE=$(stat -c '%s' "$G4"); fi
fi
CONFIRMED_SHA256=$(sha256_file "$CONFIRMED")
CONFIRMED_SIZE=$GEN3_SIZE
HOSTED_ARGS_TEXT=""
if [ "${#HOSTED_ARGS[@]}" -gt 0 ]; then
    HOSTED_ARGS_TEXT=$(printf '%s ' "${HOSTED_ARGS[@]}")
    HOSTED_ARGS_TEXT=${HOSTED_ARGS_TEXT% }
fi
if [ -z "$HOSTED_ARGS_TEXT" ]; then HOSTED_ARGS_TEXT="<compiler-defaults>"; fi

FAILED_STAGE="source_identity"
python3 scripts/check_bootstrap_xu_boundary.py --strict-freeze --json >"$tmp/boundary.final.json"
python3 - "$BOUNDARY_JSON" "$tmp/boundary.final.json" <<'PY_CHECK'
import json, sys
before, after = [json.load(open(p))['source_manifest'] for p in sys.argv[1:]]
for key in ('seed_sha256', 'closure_sha256'):
    if before[key] != after[key]:
        raise SystemExit('build_hosted_chain: source changed during chain: ' + key)
PY_CHECK


# Candidate builds write only their explicit destination. Product builds
# also install sibling tools and cross-target compiler copies.
FAILED_STAGE="artifact"
mkdir -p "$(dirname "$DEST")"
if [ -f "$DEST" ]; then
    cp "$DEST" "${DEST}.bak"
    echo "build_hosted_chain: backed up $DEST to ${DEST}.bak"
fi
# A live or signature-cached Mach-O must get a new inode even if its bytes
# happen to match. Truncating it in place can make macOS SIGKILL later starts.
bash ./scripts/install_product_executable.sh "$CONFIRMED" "$DEST"
if [ "$CANDIDATE_ONLY" = 1 ]; then
    T_INSTALL=$((SECONDS - STAGE_T0))
    echo "build_hosted_chain: candidate=$DEST (no product/tool/platform installation)"
else
    echo "build_hosted_chain: installed $DEST"
    T_INSTALL=$((SECONDS - STAGE_T0))
    if [ "${XU_SKIP_TOOLS:-0}" != 1 ]; then
        STAGE_T0=$SECONDS
        FAILED_STAGE="product_tools"
        ./scripts/build_product_tools.sh "$DEST" "$(dirname "$DEST")"
        T_TOOLS=$((SECONDS - STAGE_T0))
        echo "build_hosted_chain: stage tools done (${T_TOOLS}s)"
    fi
    STAGE_T0=$SECONDS
    FAILED_STAGE="cross_targets"
    ./scripts/build_platform_xu.sh "$DEST" bin/platform
    T_CROSS=$((SECONDS - STAGE_T0))
    echo "build_hosted_chain: stage cross done (${T_CROSS}s)"
fi
# Write provenance only after every requested install step succeeds.  A failed
# tool/cross build therefore cannot leave a sidecar that looks valid.
FAILED_STAGE="provenance"
PROVENANCE_PATH="${DEST}.provenance"
cat >"$tmp/provenance.final" <<EOF
schema=2
status=PASS
lane=$SEED_LANE
hosted_profile=$HOSTED_PROFILE
hosted_args=$HOSTED_ARGS_TEXT
target_os=$(uname -s)
target_arch=$(uname -m)
repo_head=$REPO_HEAD
seed_path=$ORIGINAL_SEED
seed_sha256=$SEED_SHA256
seed_syntax_bridge=$SEED_SYNTAX_BRIDGE
bridge_syntax_seed_sha256=$BRIDGE_SYNTAX_SEED_SHA256
seed_manifest_bridge=$SEED_MANIFEST_BRIDGE
bridge_socket_sha256=$BRIDGE_SOCKET_SHA256
bridge_exec_sha256=$BRIDGE_EXEC_SHA256
bridge_seed_sha256=$BRIDGE_SEED_SHA256
bridge_const_source_sha256=$BRIDGE_CONST_SOURCE_SHA256
bridge_math_source_sha256=$BRIDGE_MATH_SOURCE_SHA256
bridge_error_syntax_source_sha256=$BRIDGE_ERROR_SYNTAX_SOURCE_SHA256
bridge_side_table_source_sha256=$BRIDGE_SIDE_TABLE_SOURCE_SHA256
source_seed_files=$SOURCE_SEED_FILES
source_seed_sha256=$SOURCE_SEED_SHA256
source_closure_files=$SOURCE_CLOSURE_FILES
source_closure_sha256=$SOURCE_CLOSURE_SHA256
gen1_sha256=$GEN1_SHA256
gen2_sha256=$GEN2_SHA256
gen3_sha256=$GEN3_SHA256
gen4_sha256=$GEN4_SHA256
gen3_size=$GEN3_SIZE
gen4_size=$GEN4_SIZE
gen2_gen3_cmp=$GEN2_GEN3_CMP
gen3_gen4_cmp=$GEN3_GEN4_CMP
fixed_point_cmp=PASS
fixed_point_pair=$FIXED_POINT_PAIR
confirmed_generation=$CONFIRMED_GENERATION
confirmed_sha256=$CONFIRMED_SHA256
confirmed_size=$CONFIRMED_SIZE
candidate_only=$CANDIDATE_ONLY
cross_targets=$([ "$CANDIDATE_ONLY" = 1 ] || [ "${XU_SKIP_CROSS:-0}" = 1 ] && echo SKIPPED || echo PASS)
EOF
mkdir -p "$(dirname "$PROVENANCE_PATH")"
mv -f "$tmp/provenance.final" "$PROVENANCE_PATH"
echo "build_hosted_chain: provenance=$PROVENANCE_PATH"
FAILED_STAGE=""
T_TOTAL=$((SECONDS - CHAIN_T0))
echo "build_hosted_chain: timings total=${T_TOTAL}s boundary=${T_BOUNDARY}s gen1=${T_GEN1}s gen2=${T_GEN2}s gen3=${T_GEN3}s gen4=${T_GEN4}s install=${T_INSTALL}s tools=${T_TOOLS}s cross=${T_CROSS}s"
echo "build_hosted_chain: chain PASS lane=$SEED_LANE hosted_profile=$HOSTED_PROFILE"
