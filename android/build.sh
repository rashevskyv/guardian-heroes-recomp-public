#!/usr/bin/env bash
# Build the signed debug APK (arm64-v8a), no Gradle: javac, d8, aapt2, zipalign, apksigner.
#
#   GH_REPO=/mnt/d/git/dev/gh-recomp android/build.sh      (in WSL, from the /root/gh/src copy)
#
# Needs generated/default (codegen) and the host CLI of a Linux SDK build, as the Switch build does.
# The APK holds the recompiled code and the runtime: no game file, no shader, no game art.
#
# Environment:
#   REXSDK_DIR     ReXGlue SDK 0.10.0 tree (default ../rexglue-sdk); the SDK edits are applied to it
#   GH_REPO        git checkout for the version number (default: this tree)
#   ANDROID_HOME   SDK with platforms;android-34, build-tools;34.0.0, ndk;27.2.12479018 (default ~/Android/Sdk)
#   JAVA_HOME      JDK 17 (default: ~/Android/jdk-17*, else javac on PATH)
#   KEYSTORE       signing key (default ~/.android/gh-debug.keystore, made once; an update needs the same key)
#   JOBS           parallel compile jobs (default 6)
set -euo pipefail

ROOT="$(cd "$(dirname "${BASH_SOURCE[0]}")/.." && pwd)"
SDK="${REXSDK_DIR:-$(cd "$ROOT/.." && pwd)/rexglue-sdk}"
GH_REPO="${GH_REPO:-$ROOT}"
ANDROID_HOME="${ANDROID_HOME:-$HOME/Android/Sdk}"
NDK="$ANDROID_HOME/ndk/27.2.12479018"
BT="$ANDROID_HOME/build-tools/34.0.0"
PLATFORM="$ANDROID_HOME/platforms/android-34/android.jar"
KEYSTORE="${KEYSTORE:-$HOME/.android/gh-debug.keystore}"
BUILD="$ROOT/out/build/android-arm64"
STAGE="$ROOT/out/android"
JAVA_HOME="${JAVA_HOME:-$(ls -d "$HOME"/Android/jdk-17* 2>/dev/null | head -1)}"
[ -z "$JAVA_HOME" ] || export JAVA_HOME PATH="$JAVA_HOME/bin:$PATH"

fail() { echo "error: $*" >&2; exit 1; }
[ -f "$ROOT/generated/default/sources.cmake" ] || fail "no generated code: run the codegen first (README, Build)"
[ -x "$SDK/out/linux-amd64/Release/rexglue" ] || fail "no host rexglue CLI: build the SDK for Linux first"
[ -f "$NDK/build/cmake/android.toolchain.cmake" ] || fail "no NDK at $NDK"
[ -x "$BT/aapt2" ] || fail "no build-tools 34.0.0 in $ANDROID_HOME"
[ -f "$PLATFORM" ] || fail "no platforms;android-34 in $ANDROID_HOME"
command -v javac >/dev/null || fail "no JDK 17: set JAVA_HOME"

python3 "$ROOT/switch/sdk-edits.py" "$SDK" >/dev/null
python3 "$ROOT/patches/sdk-edits-gh.py" "$SDK"
python3 "$ROOT/patches/sdk-edits-android.py" "$SDK"

echo "== native code"
cmake -S "$ROOT" -B "$BUILD" -G Ninja -DCMAKE_BUILD_TYPE=Release \
    -DCMAKE_TOOLCHAIN_FILE="$NDK/build/cmake/android.toolchain.cmake" \
    -DANDROID_ABI=arm64-v8a -DANDROID_PLATFORM=android-30 -DANDROID_STL=c++_shared \
    -DREXSDK_DIR="$SDK" -DREXGLUE_ENABLE_TRACY=OFF >/dev/null
cmake --build "$BUILD" --target gh rexgpu-xenos -- -j"${JOBS:-6}"

COUNT=$(git -C "$GH_REPO" -c safe.directory='*' rev-list --count HEAD)
VERSION="0.$COUNT.$(git -C "$GH_REPO" -c safe.directory='*' rev-parse --short=7 HEAD)"
[ -z "$(git -C "$GH_REPO" -c safe.directory='*' status --porcelain -uno)" ] || VERSION="$VERSION-dirty"
echo "== APK $VERSION"
rm -rf "$STAGE"
mkdir -p "$STAGE/classes" "$STAGE/dex" "$STAGE/res/drawable" "$STAGE/lib/arm64-v8a"
LLVM="$NDK/toolchains/llvm/prebuilt/linux-x86_64"
for so in "$BUILD/libmain.so" "$SDK/out/android-arm64/librexruntime.so" \
          "$SDK/out/android-arm64/librexgpu-xenos.so" "$LLVM/sysroot/usr/lib/aarch64-linux-android/libc++_shared.so"; do
    "$LLVM/bin/llvm-strip" --strip-unneeded -o "$STAGE/lib/arm64-v8a/$(basename "$so")" "$so"
done

# core-lambda-stubs.jar: android.jar has no LambdaMetafactory; d8 turns the lambdas into classes.
find "$SDK/thirdparty/sdl3/android-project/app/src/main/java" "$ROOT/android/java" -name '*.java' > "$STAGE/sources.txt"
javac -nowarn -Xlint:-options -source 8 -target 8 -bootclasspath "$PLATFORM" \
    -classpath "$PLATFORM:$BT/core-lambda-stubs.jar" -d "$STAGE/classes" @"$STAGE/sources.txt"
find "$STAGE/classes" -name '*.class' > "$STAGE/classes.txt"
"$BT/d8" --release --min-api 30 --lib "$PLATFORM" --output "$STAGE/dex" @"$STAGE/classes.txt"

# The icon is ours (a plain shield), not the game's art.
cp "$ROOT/android/icon.xml" "$STAGE/res/drawable/icon.xml"
"$BT/aapt2" compile --dir "$STAGE/res" -o "$STAGE/compiled.zip"
"$BT/aapt2" link -o "$STAGE/unsigned.apk" -I "$PLATFORM" --manifest "$ROOT/android/AndroidManifest.xml" \
    "$STAGE/compiled.zip" --min-sdk-version 30 --target-sdk-version 34 \
    --version-code "$COUNT" --version-name "$VERSION" --replace-version
python3 - "$STAGE/unsigned.apk" "$STAGE" <<'EOF'
import sys, zipfile, pathlib
apk, stage = sys.argv[1], pathlib.Path(sys.argv[2])
with zipfile.ZipFile(apk, 'a', zipfile.ZIP_DEFLATED) as z:
    z.write(stage / 'dex/classes.dex', 'classes.dex')
    for so in sorted((stage / 'lib').rglob('*.so')):
        z.write(so, so.relative_to(stage).as_posix())
EOF
"$BT/zipalign" -p -f 4 "$STAGE/unsigned.apk" "$STAGE/aligned.apk"

if [ ! -f "$KEYSTORE" ]; then
    echo "== making a debug signing key: $KEYSTORE"
    mkdir -p "$(dirname "$KEYSTORE")"
    keytool -genkeypair -keystore "$KEYSTORE" -storepass android -keypass android -alias gh \
        -keyalg RSA -keysize 2048 -validity 10000 -dname "CN=gh-recomp debug" >/dev/null 2>&1
fi
APK="$STAGE/gh-android-$VERSION.apk"
"$BT/apksigner" sign --ks "$KEYSTORE" --ks-pass pass:android --ks-key-alias gh --v4-signing-enabled false \
    --out "$APK" "$STAGE/aligned.apk"
"$BT/apksigner" verify "$APK"
rm -rf "$STAGE"/{classes,dex,res,lib,sources.txt,classes.txt,compiled.zip,unsigned.apk,aligned.apk}
echo "APK: $APK"
