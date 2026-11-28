#!/usr/bin/env bash
# Build the standalone Xu NFC Writer APK using installed Android SDK build-tools.
set -euo pipefail
ROOT="$(cd "$(dirname "$0")" && pwd)"
SDK="${ANDROID_HOME:-$HOME/Library/Android/sdk}"
BT="${ANDROID_BUILD_TOOLS:-$(ls -d "$SDK"/build-tools/* | sort -V | tail -n1)}"
PLATFORM="${ANDROID_PLATFORM:-$(ls -d "$SDK"/platforms/android-* | sort -V | tail -n1)/android.jar}"

OUT="$ROOT/build"
GEN="$OUT/gen"
OBJ="$OUT/obj"
RES="$OUT/res.zip"
rm -rf "$GEN" "$OBJ"
mkdir -p "$GEN" "$OBJ"

"$BT/aapt2" compile --dir "$ROOT/res" -o "$RES"
"$BT/aapt2" link \
  -o "$OUT/unaligned.apk" \
  -I "$PLATFORM" \
  --manifest "$ROOT/AndroidManifest.xml" \
  --java "$GEN" \
  --min-sdk-version 26 \
  --target-sdk-version 35 \
  "$RES"

javac --release 11 -classpath "$PLATFORM" -d "$OBJ" \
  "$GEN/org/xulang/nfcwriter/R.java" \
  "$ROOT/src/org/xulang/nfcwriter/MainActivity.java"

"$BT/d8" --min-api 26 --lib "$PLATFORM" --output "$OUT" \
  $(find "$OBJ" -name '*.class')

(
  cd "$OUT"
  python3 -c '
import zipfile
with zipfile.ZipFile("unaligned.apk", "a") as zf:
    zf.write("classes.dex", "classes.dex")
'
)

"$BT/zipalign" -f 4 "$OUT/unaligned.apk" "$OUT/aligned.apk"

KEYSTORE="$OUT/debug.keystore"
if [[ ! -f "$KEYSTORE" ]]; then
  keytool -genkeypair -v -keystore "$KEYSTORE" -storepass android -alias androiddebugkey \
    -keypass android -keyalg RSA -keysize 2048 -validity 10000 \
    -dname "CN=XuNfcDebug,O=XuLang,C=US" >/dev/null 2>&1
fi

"$BT/apksigner" sign \
  --ks "$KEYSTORE" \
  --ks-pass pass:android \
  --key-pass pass:android \
  --out "$OUT/xu-nfc-writer.apk" \
  "$OUT/aligned.apk"

echo "Built $OUT/xu-nfc-writer.apk"
