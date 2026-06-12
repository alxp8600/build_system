#!/usr/bin/env bash
# Android 平台构建脚本
set -euo pipefail

: "${PRODUCT:?}" "${VERSION:?}" "${CHANNEL:?}" "${BUILD_ID:?}" "${GIT_SHA:?}"
: "${ANDROID_NDK_HOME:?ANDROID_NDK_HOME not set}"

BUILD_TYPE="${BUILD_TYPE:-RelWithDebInfo}"
ABIS="${ABIS:-arm64-v8a armeabi-v7a}"
OUT_DIR="$(pwd)/build/android"
DIST_DIR="$OUT_DIR/dist"
SYM_DIR="$OUT_DIR/symbols"

mkdir -p "$DIST_DIR" "$SYM_DIR"
echo "▶ Building Android SDK | ${BUILD_TYPE} | ABIs=${ABIS}"

for ABI in $ABIS; do
    BUILD_SUBDIR="$OUT_DIR/build-$ABI"
    mkdir -p "$BUILD_SUBDIR"
    pushd "$BUILD_SUBDIR" >/dev/null

    cmake ../../.. \
        -G "Ninja" \
        -DCMAKE_TOOLCHAIN_FILE="$ANDROID_NDK_HOME/build/cmake/android.toolchain.cmake" \
        -DANDROID_ABI="$ABI" \
        -DANDROID_PLATFORM=android-21 \
        -DCMAKE_BUILD_TYPE="$BUILD_TYPE" \
        -DSDK_VERSION="$VERSION" \
        -DSDK_CHANNEL="$CHANNEL" \
        -DSDK_BUILD_ID="$BUILD_ID" \
        -DSDK_GIT_SHA="$GIT_SHA"

    ninja -j"$(nproc)"
    ctest --output-on-failure --output-junit "$OUT_DIR/junit-$ABI.xml" || true

    # 分离符号
    SO_FILE="$BUILD_SUBDIR/lib${PRODUCT//-/}.so"
    if [[ -f "$SO_FILE" ]]; then
        SYM_OUT="$SYM_DIR/$ABI"
        mkdir -p "$SYM_OUT"
        "$ANDROID_NDK_HOME/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-objcopy" \
            --only-keep-debug "$SO_FILE" "$SYM_OUT/lib${PRODUCT//-/}.so.sym"
        "$ANDROID_NDK_HOME/toolchains/llvm/prebuilt/linux-x86_64/bin/llvm-strip" \
            --strip-debug "$SO_FILE"
        mkdir -p "$DIST_DIR/jni/$ABI"
        cp "$SO_FILE" "$DIST_DIR/jni/$ABI/"
    fi
    popd >/dev/null
done

# 组装 AAR
pushd android-wrapper >/dev/null
./gradlew :sdk:assembleRelease \
    -PsdkVersion="$VERSION" \
    -PsdkChannel="$CHANNEL" \
    -PsdkBuildId="$BUILD_ID" \
    -PnativeLibsDir="$DIST_DIR/jni"

AAR_OUT=$(find sdk/build/outputs/aar -name "*.aar" | head -1)
cp "$AAR_OUT" "$DIST_DIR/${PRODUCT}-${VERSION}-${CHANNEL}.aar"
# ProGuard / R8 mapping
if [[ -f sdk/build/outputs/mapping/release/mapping.txt ]]; then
    cp sdk/build/outputs/mapping/release/mapping.txt "$SYM_DIR/mapping.txt"
fi
popd >/dev/null

# SHA256
( cd "$DIST_DIR" && sha256sum *.aar > "${PRODUCT}-${VERSION}-${CHANNEL}.aar.sha256" )

echo "✓ Android build done → $DIST_DIR"