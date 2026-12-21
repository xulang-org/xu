#!/usr/bin/env bash
# Build product sibling tools with a hosted `xu` (`xu build <dir>`).
# Call after a self-host hop so xu-fmt / xu-doctor / xu-map / xu-doc / xu-desktop
# match the new compiler. xu.xun lives in each dir; do not pass it on the CLI.
#
# Usage: scripts/build_product_tools.sh <xu> [out-dir] [tool-name]
set -euo pipefail
cd "$(dirname "$0")/.."

if [ "$#" -lt 1 ]; then
    echo "usage: scripts/build_product_tools.sh <xu> [out-dir]" >&2
    exit 1
fi

XU=$1
OUT=${2:-bin}
tool_only=${3:-}
case "$tool_only" in
    ""|xu-doctor|xu-fmt|xu-map|xu-doc|xu-desktop|xu-phone|xu-setup|xu-update|xu-lsp|xu-native|xu-xacp) ;;
    *) echo "build_product_tools: unknown tool: $tool_only" >&2; exit 1 ;;
esac
PRODUCT_RUN="$PWD/scripts/run_product_compiler.sh"
[ -x "$PRODUCT_RUN" ] || {
    echo "build_product_tools: missing product compiler wrapper: $PRODUCT_RUN" >&2
    exit 1
}
mkdir -p "$OUT"
tools_staged=$(mktemp -d "$OUT/.product-tools.XXXXXX")
trap 'python3 -c "import shutil, sys; shutil.rmtree(sys.argv[1], ignore_errors=True)" "$tools_staged"' EXIT

install_one() {
    bash ./scripts/install_product_executable.sh "$1" "$2"
}

TOOLS_T0=$SECONDS
TOOL_TIMINGS=""

build_one() {
    src=$1
    name=$2
    if [ -n "$tool_only" ] && [ "$name" != "$tool_only" ]; then return; fi
    if [ "${OS:-}" = Windows_NT ]; then name="$name.exe"; fi
    tool_t0=$SECONDS
    echo "build_product_tools: $name"
    if [ "$name" = xu-setup.exe ] && [ "$("$XU" env HOST_ARCH)" = x64 ]; then
        if python3 scripts/pack_windows_ui_oneexe.py --src "$src/main.xu" \
            --no-webview --no-publish --xu "$XU" -o "$tools_staged/$name" 2>/dev/null; then
            install_one "$tools_staged/$name" "$OUT/$name"
            tool_dt=$((SECONDS - tool_t0))
            TOOL_TIMINGS="${TOOL_TIMINGS} ${name}=${tool_dt}s"
            echo "build_product_tools: $name done (${tool_dt}s)"
            return
        fi
        echo "build_product_tools: Windows UI setup unavailable; falling back to standard setup" >&2
    fi
    if [ "$name" = xu-setup ] && [ "$("$XU" env HOST_OS)" = macos ]; then
        if python3 scripts/pack_macos_ui_oneexe.py --src "$src/main.xu" \
            --no-webview --xu "$XU" -o "$tools_staged/$name"; then
            install_one "$tools_staged/$name" "$OUT/$name"
            tool_dt=$((SECONDS - tool_t0))
            TOOL_TIMINGS="${TOOL_TIMINGS} ${name}=${tool_dt}s"
            echo "build_product_tools: $name done (${tool_dt}s)"
            return
        fi
        echo "build_product_tools: macOS UI setup unavailable; falling back to console setup" >&2
    fi
    # After gen1/gen2/gen3 the compiler hop can sit near 6GiB RSS. The next
    # `xu build` is a new process; macOS may still SIGKILL it (137). Retry once.
    if ! "$PRODUCT_RUN" "$XU" build "$src" -o "$tools_staged/$name"; then
        if [ "$name" = xu-setup ] || [ "$name" = xu-setup.exe ]; then
            echo "build_product_tools: desktop setup failed; falling back to console setup (--no-desktop)" >&2
            "$PRODUCT_RUN" "$XU" build "$src" --no-desktop -o "$tools_staged/$name"
        else
            echo "build_product_tools: retry $name" >&2
            "$PRODUCT_RUN" "$XU" build "$src" -o "$tools_staged/$name"
        fi
    fi
    install_one "$tools_staged/$name" "$OUT/$name"
    tool_dt=$((SECONDS - tool_t0))
    TOOL_TIMINGS="${TOOL_TIMINGS} ${name}=${tool_dt}s"
    echo "build_product_tools: $name done (${tool_dt}s)"
}

build_one src/cmd/doctor xu-doctor
build_one src/cmd/fmt xu-fmt
build_one src/cmd/map xu-map
build_one src/cmd/doc xu-doc
build_one src/cmd/desktop xu-desktop
build_one src/cmd/phone xu-phone
build_one src/cmd/setup xu-setup
build_one src/cmd/update xu-update
build_one src/cmd/lsp xu-lsp
build_one src/cmd/native xu-native
build_one src/cmd/xacp xu-xacp
echo "build_product_tools: timings total=$((SECONDS - TOOLS_T0))s${TOOL_TIMINGS}"
