#!/usr/bin/env bash
# iOS / macOS 平台构建脚本（生成 XCFramework）
set -euo pipefail

: "${PRODUCT:?}" "${VERSION:?}" "${CHANNEL:?}" "${BUILD_ID:?}" "${GIT_SHA:?}"

BUILD_TYPE="${BUILD_TYPE:-RelWithDebInfo}"
OUT_DIR="$(pwd)/build/ios"
DIST_DIR="$OUT_DIR/dist"
SYM_DIR="$OUT_DIR/symbols"
FRAMEWORK_NAME="${FRAMEWORK_NAME:-AVSDK}"

mkdir -p "$DIST_DIR" "$SYM_DIR"
echo "▶ Building iOS SDK | ${BUILD_TYPE}"

build_slice() {
    local sdk="$1" arch="$2" tag="$3"
    local out="$OUT_DIR/$tag"
    mkdir -p "$out"
    cmake -B "$out" -S . -G Xcode \
        -DCMAKE_SYSTEM_NAME=iOS \
        -DCMAKE_OSX_SYSROOT="$sdk" \
        -DCMAKE_OSX_ARCHITECTURES="$arch" \
        -DCMAKE_OSX_DEPLOYMENT_TARGET=12.0 \
        -DCMAKE_BUILD_TYPE="$BUILD_TYPE" \
        -DSDK_VERSION="$VERSION" \
        -DSDK_CHANNEL="$CHANNEL" \
        -DSDK_BUILD_ID="$BUILD_ID" \
        -DSDK_GIT_SHA="$GIT_SHA" \
        -DBUILD_SHARED_LIBS=OFF
    cmake --build "$out" --config "$BUILD_TYPE" --parallel
}

build_slice iphoneos          "arm64"        device
build_slice iphonesimulator   "arm64;x86_64" simulator

# 创建 XCFramework
xcodebuild -create-xcframework \
    -framework "$OUT_DIR/device/$BUILD_TYPE-iphoneos/${FRAMEWORK_NAME}.framework" \
    -framework "$OUT_DIR/simulator/$BUILD_TYPE-iphonesimulator/${FRAMEWORK_NAME}.framework" \
    -output "$DIST_DIR/${FRAMEWORK_NAME}.xcframework"

# 收集 dSYM
for slice in device simulator; do
    find "$OUT_DIR/$slice" -name "*.dSYM" -exec cp -R {} "$SYM_DIR/" \;
done

# 打包并 zip
( cd "$DIST_DIR" && zip -ry "${PRODUCT}-${VERSION}-${CHANNEL}.xcframework.zip" "${FRAMEWORK_NAME}.xcframework" )
( cd "$SYM_DIR"  && zip -ry "${FRAMEWORK_NAME}.dSYM.zip" *.dSYM )

# SHA256
( cd "$DIST_DIR" && shasum -a 256 *.zip > "${PRODUCT}-${VERSION}-${CHANNEL}.xcframework.zip.sha256" )

echo "✓ iOS build done → $DIST_DIR"