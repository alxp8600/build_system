#!/usr/bin/env bash
# Linux 平台构建脚本（同时给 macOS native 复用，只是工具链不同）
set -euo pipefail

: "${PRODUCT:?}" "${VERSION:?}" "${CHANNEL:?}" "${BUILD_ID:?}" "${GIT_SHA:?}"

PLAT="${PLATFORM:-linux}"
BUILD_TYPE="${BUILD_TYPE:-RelWithDebInfo}"
OUT_DIR="$(pwd)/build/${PLAT}"
DIST_DIR="$OUT_DIR/dist"
SYM_DIR="$OUT_DIR/symbols"
mkdir -p "$DIST_DIR" "$SYM_DIR"

echo "▶ Building ${PLAT} SDK | ${BUILD_TYPE}"

cmake -S . -B "$OUT_DIR/build" -G Ninja \
    -DCMAKE_BUILD_TYPE="$BUILD_TYPE" \
    -DSDK_VERSION="$VERSION" \
    -DSDK_CHANNEL="$CHANNEL" \
    -DSDK_BUILD_ID="$BUILD_ID" \
    -DSDK_GIT_SHA="$GIT_SHA" \
    -DENABLE_COVERAGE=ON

cmake --build "$OUT_DIR/build" --parallel
ctest --test-dir "$OUT_DIR/build" --output-on-failure --output-junit "$OUT_DIR/junit.xml" || true

# 覆盖率
if command -v gcovr >/dev/null 2>&1; then
    mkdir -p build/coverage
    gcovr -r . --json-summary build/coverage/summary.json --html-details build/coverage/index.html || true
fi

# 分离符号
find "$OUT_DIR/build" -maxdepth 3 -name "*.so" -o -name "*.dylib" | while read -r lib; do
    base="$(basename "$lib")"
    if [[ "$PLAT" == "macos" ]]; then
        dsymutil "$lib" -o "$SYM_DIR/${base}.dSYM"
        strip -x "$lib"
    else
        objcopy --only-keep-debug "$lib" "$SYM_DIR/${base}.debug"
        objcopy --strip-debug "$lib"
        objcopy --add-gnu-debuglink="$SYM_DIR/${base}.debug" "$lib"
    fi
    cp "$lib" "$DIST_DIR/"
done

# 拷头文件
mkdir -p "$DIST_DIR/include"
cp -R include/* "$DIST_DIR/include/" 2>/dev/null || true

# 打包
ARCH="$(uname -m)"
PKG="${PRODUCT}-${VERSION}-${CHANNEL}-${PLAT}-${ARCH}.tar.gz"
( cd "$DIST_DIR" && tar -czf "$PKG" --exclude="*.tar.gz" --exclude="*.sha256" . )
( cd "$DIST_DIR" && sha256sum "$PKG" > "${PKG}.sha256" )

echo "✓ ${PLAT} build done → $DIST_DIR"