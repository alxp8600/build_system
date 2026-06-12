#!/usr/bin/env bash
# 把 publish/ 目录的产物上传到 Portal
set -euo pipefail

: "${PRODUCT:?}" "${VERSION:?}" "${CHANNEL:?}" "${BUILD_ID:?}"
: "${PORTAL_URL:?}" "${PORTAL_TOKEN:?}"

PUBLISH_DIR="$(pwd)/publish/${PRODUCT}/${VERSION}/${BUILD_ID}"
[[ -d "$PUBLISH_DIR" ]] || { echo "publish dir not found: $PUBLISH_DIR"; exit 1; }
[[ -f "$PUBLISH_DIR/manifest.json" ]] || { echo "manifest.json missing"; exit 1; }

API="${PORTAL_URL}/api/v1/builds"

# 1) 注册 build
echo "▶ Registering build with Portal..."
RESP=$(curl -fsS -X POST "$API" \
    -H "Authorization: Bearer $PORTAL_TOKEN" \
    -H "Content-Type: application/json" \
    --data-binary @"$PUBLISH_DIR/manifest.json")

BUILD_KEY=$(echo "$RESP" | jq -r '.build_key')
UPLOAD_BASE=$(echo "$RESP" | jq -r '.upload_base_url')
echo "  build_key=$BUILD_KEY"

# 2) 上传所有产物文件（保持相对路径）
echo "▶ Uploading artifacts..."
pushd "$PUBLISH_DIR" >/dev/null
find . -type f ! -name 'manifest.json' | while read -r f; do
    rel="${f#./}"
    # 跳过 sha256/中间临时文件等
    case "$rel" in
        *.sha256) continue ;;
    esac
    echo "  ↑ $rel"
    curl -fsS -X PUT "${UPLOAD_BASE}/${rel}" \
        -H "Authorization: Bearer $PORTAL_TOKEN" \
        -H "X-Build-Key: $BUILD_KEY" \
        --data-binary @"$f" >/dev/null
done
popd >/dev/null

# 3) finalize
echo "▶ Finalizing..."
curl -fsS -X POST "$API/$BUILD_KEY/finalize" \
    -H "Authorization: Bearer $PORTAL_TOKEN" \
    -H "Content-Type: application/json" \
    -d "{\"approver\":\"${APPROVER:-ci-bot}\"}"

echo "✓ Published: ${PORTAL_URL}/builds/${BUILD_KEY}"