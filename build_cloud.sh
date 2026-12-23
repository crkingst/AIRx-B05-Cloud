#!/usr/bin/env bash
# Only runs on a disposable hosted Linux runner; no Windows/WSL changes.
set -Eeuo pipefail
KIT="$(cd -- "$(dirname -- "$0")" && pwd)"
OUT="$KIT/dist"
mkdir -p "$OUT"
exec > >(tee -a "$OUT/build.log") 2>&1
trap 'echo "BUILD STOPPED at line $LINENO; inspect build.log. No APK installed." >&2' ERR
[[ "${GITHUB_ACTIONS:-}" == true && "${RUNNER_OS:-}" == Linux && "$(uname -m)" == x86_64 ]] || { echo 'Run on GitHub hosted x64 Linux only.'; exit 2; }
WORK="${RUNNER_TEMP:?}/airx-native"
SRC="$WORK/source"
BUILD="$WORK/build"
SDK="${ANDROID_HOME:-${ANDROID_SDK_ROOT:-}}"
TAG=21.3-Omega
COMMIT=a3a448d26b8d560a65655dab2cd122994dc4e146
NDK=21.4.7075529
JOBS=4
mkdir -p "$WORK"
# Ubuntu hosted runner only: reclaim preinstalled toolchains not used for this job.
for d in /usr/share/dotnet /opt/ghc /usr/local/lib/android/sdk/ndk /opt/hostedtoolcache/CodeQL; do
  if [[ -d "$d" ]]; then sudo rm -rf -- "$d"; fi
done
sudo apt-get update
sudo apt-get install -y autoconf automake autopoint bison build-essential ccache cmake curl flex gawk gettext git gperf lib32stdc++6 lib32z1 lib32z1-dev libcurl4-openssl-dev libtool libssl-dev libffi-dev nasm openjdk-17-jdk pkg-config python3 python3-pil python3-distutils unzip zip zlib1g-dev
export JAVA_HOME=/usr/lib/jvm/java-17-openjdk-amd64
export PATH="$JAVA_HOME/bin:$PATH"
java -version
[[ -d "$SDK" ]] || { echo 'Hosted Android SDK missing'; exit 2; }
SM="$SDK/cmdline-tools/latest/bin/sdkmanager"
[[ -x "$SM" ]] || SM="$(command -v sdkmanager)"
export ANDROID_HOME="$SDK" ANDROID_SDK_ROOT="$SDK"
# Hosted runner image already supplies SDK license files; repository owner must agree to SDK terms before dispatching.
"$SM" --sdk_root="$SDK" 'platform-tools' 'platforms;android-34' 'build-tools;33.0.1' "ndk;$NDK"
export ANDROID_NDK_HOME="$SDK/ndk/$NDK" ANDROID_NDK_ROOT="$SDK/ndk/$NDK"
free_kb=$(df -Pk "$WORK" | awk 'NR==2 {print $4}')
df -h "$WORK"
if (( free_kb < 30*1024*1024 )); then echo 'Less than 30 GiB available after setup. Native compile stopped rather than switch to paid runner.'; exit 2; fi
mkdir -p "$HOME/.android"
if [[ ! -f "$HOME/.android/debug.keystore" ]]; then
  keytool -genkeypair -keystore "$HOME/.android/debug.keystore" -alias androiddebugkey -dname 'CN=Android Debug,O=Android,C=US' -keypass android -storepass android -keyalg RSA -keysize 2048 -validity 10000
fi
# Compile upstream native source, not an APK repack or external Kodi launch.
git clone --depth 1 --branch "$TAG" https://github.com/xbmc/xbmc.git "$SRC"
[[ "$(git -C "$SRC" rev-parse HEAD)" == "$COMMIT" ]] || { echo 'Unexpected upstream revision'; exit 2; }
python3 "$KIT/prepare_source.py" "$SRC"
git -C "$SRC" add -N addons/plugin.video.airxelite
git -C "$SRC" diff --binary > "$OUT/AIRx_B06_source_changes.patch"
printf '%s %s\n' "$TAG" "$COMMIT" > "$OUT/AIRx_B06_upstream.txt"
python3 "$KIT/tests/check_kit.py"
(cd "$KIT/b06" && python3 -m unittest discover -v)
# Test the upstream tutorial plugin with desktop API doubles; not native execution.
bash "$KIT/fetch_example.sh"
cp "$KIT/tests/plugin.video.example-3.0.2.zip" "$OUT/"
cp "$KIT/tests/plugin.video.airxruntimeprobe-1.0.0.zip" "$OUT/"
cd "$SRC/tools/depends"
./bootstrap
./configure --with-tarballs="$WORK/tarballs" --host=aarch64-linux-android --with-sdk-path="$SDK" --with-ndk-path="$SDK/ndk/$NDK" --prefix="$WORK/depends" --enable-debug=no
make -j"$JOBS"
make -C "$SRC/tools/depends/target/cmakebuildsys" BUILD_DIR="$BUILD"
make -C "$BUILD" -j"$JOBS"
marker="$WORK/apk-build-start"; touch "$marker"
make -C "$BUILD" apk
mapfile -t apks < <(find "$SRC" "$BUILD" -maxdepth 1 -type f -name 'kodiapp-*.apk' -newer "$marker" -print)
if ((${#apks[@]} != 1)); then echo 'Expected exactly one fresh native APK.'; exit 3; fi
APK="${apks[0]}"
"$SDK/build-tools/33.0.1/apksigner" verify "$APK"
"$SDK/build-tools/33.0.1/aapt" dump badging "$APK" > "$OUT/AIRx_B06_badging.txt"
grep -q "package: name='com.airx.elite.b06'" "$OUT/AIRx_B06_badging.txt"
grep -q "application-label:'AIRx Elite Media HUB'" "$OUT/AIRx_B06_badging.txt"
python3 "$KIT/tests/verify_apk.py" "$APK"
DEST="$OUT/AIRx_B06_NATIVE_ANDROID_ARM64_TEST.apk"
cp "$APK" "$DEST"
(cd "$OUT" && sha256sum "$(basename "$DEST")" > SHA256SUMS.txt)
echo "APK PACKAGE VERIFIED (not device-tested): $DEST"
