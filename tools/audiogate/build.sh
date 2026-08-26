#!/usr/bin/env bash
# Build audiogate for arm64 Android (API 34+)
#
# Prerequisites:
#   - Android NDK installed
#   - Set ANDROID_NDK_HOME, or ANDROID_HOME, or let auto-detection find it
#
# Auto-detection checks (in order):
#   1. $ANDROID_NDK_HOME
#   2. $ANDROID_HOME/ndk/<version>
#   3. ~/Android/Sdk/ndk/<version>
#   4. ~/Library/Android/sdk/ndk/<version>   (macOS)
#   5. C:\Users\<user>\AppData\Local\Android\Sdk\ndk\<version>  (Windows)
#
# Usage:
#   bash tools/audiogate/build.sh          # build arm64 binary
#   bash tools/audiogate/build.sh clean    # remove build artifacts
#
# The resulting binary is statically linked; runs on any Android 14+ device.

set -eu
SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
OUT_BIN="$SCRIPT_DIR/audiogate"
SOURCE="$SCRIPT_DIR/audiogate.c"

if [ "${1:-}" = "clean" ]; then
    rm -f "$OUT_BIN"
    echo "Cleaned."
    exit 0
fi

if [ ! -f "$SOURCE" ]; then
    echo "Error: source file not found: $SOURCE" >&2
    exit 1
fi

# ── locate NDK ──────────────────────────────────────────────────────────────

find_ndk() {
    # 1. explicit env var
    if [ -n "${ANDROID_NDK_HOME:-}" ] && [ -d "$ANDROID_NDK_HOME" ]; then
        echo "$ANDROID_NDK_HOME"
        return 0
    fi

    # helper: find newest ndk under a parent dir
    _newest() {
        local parent="$1"
        if [ ! -d "$parent" ]; then return 1; fi
        local found=""
        for d in "$parent"/*/; do
            [ -d "$d" ] || continue
            local bn="$(basename "$d")"
            # match version-ish names: 27.0.12077973, 26.3.11579264, etc.
            if [[ "$bn" =~ ^[0-9]+\.[0-9]+ ]]; then
                found="$d"
            fi
        done
        if [ -n "$found" ]; then
            echo "${found%/}"
            return 0
        fi
        return 1
    }

    # 2. $ANDROID_HOME/ndk
    if [ -n "${ANDROID_HOME:-}" ]; then
        local ndk
        ndk=$(_newest "$ANDROID_HOME/ndk") && { echo "$ndk"; return 0; }
    fi

    # 3. Common OS paths
    local home="${HOME:-$USERPROFILE}"

    case "$(uname -s)" in
        Darwin)
            ndk=$(_newest "$home/Library/Android/sdk/ndk") && { echo "$ndk"; return 0; }
            ;;
        MINGW*|MSYS*|CYGWIN*)
            # Try LOCALAPPDATA first, then home/AppData
            ndk=$(_newest "${LOCALAPPDATA:-$home/AppData/Local}/Android/Sdk/ndk") && { echo "$ndk"; return 0; }
            ;;
        Linux*)
            ndk=$(_newest "$home/Android/Sdk/ndk") && { echo "$ndk"; return 0; }
            ;;
    esac

    return 1
}

NDK=$(find_ndk) || true

if [ -z "${NDK:-}" ] || [ ! -d "$NDK" ]; then
    echo "Error: Could not find Android NDK." >&2
    echo "" >&2
    echo "Tried:" >&2
    echo "  - \$ANDROID_NDK_HOME  (${ANDROID_NDK_HOME:-not set})" >&2
    echo "  - \$ANDROID_HOME/ndk/ (${ANDROID_HOME:-not set})" >&2
    echo "  - ~/Android/Sdk/ndk/" >&2
    echo "  - ~/Library/Android/sdk/ndk/ (macOS)" >&2
    echo "  - %LOCALAPPDATA%/Android/Sdk/ndk/ (Windows)" >&2
    echo "" >&2
    echo "Install the NDK:" >&2
    echo "  https://developer.android.com/ndk/downloads" >&2
    echo "" >&2
    echo "Or via sdkmanager:" >&2
    echo "  sdkmanager --install 'ndk;27.0.12077973'" >&2
    echo "" >&2
    echo "Then re-run this script." >&2
    exit 1
fi

echo "NDK: $NDK"

# ── find aarch64 clang ───────────────────────────────────────────────────────

HOST_TAG=""
case "$(uname -s)" in
    Linux*)  HOST_TAG="linux-x86_64" ;;
    Darwin*)
        HOST_TAG="darwin-x86_64"
        [ -d "$NDK/toolchains/llvm/prebuilt/darwin-arm64" ] && HOST_TAG="darwin-arm64"
        ;;
    MINGW*|MSYS*|CYGWIN*) HOST_TAG="windows-x86_64" ;;
    *) echo "Error: unsupported OS: $(uname -s)" >&2; exit 1 ;;
esac

CLANG=""
for api in 34 33 31 30 29 28 26 24; do
    candidate="$NDK/toolchains/llvm/prebuilt/$HOST_TAG/bin/aarch64-linux-android${api}-clang"
    if [ -f "$candidate" ]; then
        CLANG="$candidate"
        break
    fi
done

if [ -z "$CLANG" ]; then
    echo "Error: Could not find aarch64-linux-android-clang" >&2
    echo "Looked under: $NDK/toolchains/llvm/prebuilt/$HOST_TAG/bin/" >&2
    echo "Available compilers:" >&2
    ls "$NDK/toolchains/llvm/prebuilt/$HOST_TAG/bin/"*clang* 2>/dev/null | head -10 >&2 || echo "  (none found)" >&2
    exit 1
fi

echo "Compiler: $CLANG"
echo "Source:   $SOURCE"
echo "Output:   $OUT_BIN"
echo ""

# ── compile ──────────────────────────────────────────────────────────────────

# -static-libgcc gives us a self-contained C runtime (no libc++/libgcc deps)
# AAudio and libm are system libraries — they live on every Android 14+ device.
"$CLANG" \
    -static-libgcc \
    -O2 \
    -Wall -Wextra \
    -Wno-unused-variable \
    -Wno-unused-function \
    -o "$OUT_BIN" \
    "$SOURCE" \
    -laaudio -lm

echo ""
echo "=== Build successful ==="
echo "Binary: $OUT_BIN"

# Strip debug symbols to save space (~13K -> ~10K)
STRIP="$NDK/toolchains/llvm/prebuilt/$HOST_TAG/bin/llvm-strip"
if [ -f "$STRIP" ]; then
    "$STRIP" "$OUT_BIN" 2>/dev/null || true
fi

ls -lh "$OUT_BIN"