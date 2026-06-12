#!/usr/bin/env bash
# 汇总各平台产物，生成 manifest.json，准备发布到 Portal
set -euo pipefail

: "${PRODUCT:?}" "${VERSION:?}" "${CHANNEL:?}" "${BUILD_ID:?}" "${GIT_SHA:?}"

ROOT="$(pwd)/build"
PUBLISH_DIR="$(pwd)/publish/${PRODUCT}/${VERSION}/${BUILD_ID}"
mkdir -p "$PUBLISH_DIR/symbols" "$PUBLISH_DIR/reports"

# Git / Jenkins 元信息
GIT_BRANCH="${BRANCH_NAME:-$(git rev-parse --abbrev-ref HEAD 2>/dev/null || echo unknown)}"
GIT_TAG="${TAG_NAME:-}"
GIT_AUTHOR="$(git log -1 --pretty=format:'%ae' || echo)"
GIT_MSG="$(git log -1 --pretty=format:'%s' | sed 's/"/\\"/g')"
BUILD_TIME="$(date -u +%Y-%m-%dT%H:%M:%SZ)"

# 复制 dist 与 symbols
artifacts_json="[]"
symbols_json="[]"

shopt -s nullglob
for plat_dir in "$ROOT"/*/; do
    plat="$(basename "$plat_dir")"
    [[ "$plat" == "coverage" ]] && continue

    if [[ -d "$plat_dir/dist" ]]; then
        plat_pub="$PUBLISH_DIR/$plat"
        mkdir -p "$plat_pub"
        cp -R "$plat_dir/dist/." "$plat_pub/"

        # 收集主产物文件
        for f in "$plat_pub"/*.{aar,zip,tar.gz}; do
            [[ -e "$f" ]] || continue
            sz=$(stat -c%s "$f" 2>/dev/null || stat -f%z "$f")
            sha=$(awk '{print $1}' "${f}.sha256" 2>/dev/null || sha256sum "$f" | awk '{print $1}')
            base="$(basename "$f")"
            artifacts_json=$(jq --arg p "$plat" --arg fn "$base" --arg sz "$sz" --arg sha "$sha" \
                '. + [{platform: $p, file: $fn, size: ($sz|tonumber), sha256: $sha}]' \
                <<<"$artifacts_json")
        done
    fi

    if [[ -d "$plat_dir/symbols" ]]; then
        sym_pub="$PUBLISH_DIR/symbols/$plat"
        mkdir -p "$sym_pub"
        cp -R "$plat_dir/symbols/." "$sym_pub/"
        # 列出符号文件
        find "$sym_pub" -type f | while read -r sf; do
            sha=$(sha256sum "$sf" | awk '{print $1}')
            rel="symbols/$plat/${sf#$sym_pub/}"
            symbols_json=$(jq --arg p "$plat" --arg f "$rel" --arg sha "$sha" \
                '. + [{platform: $p, file: $f, sha256: $sha}]' \
                <<<"$symbols_json")
        done
    fi
done
shopt -u nullglob

# 生成 manifest.json
cat > "$PUBLISH_DIR/manifest.json" <<EOF
{
  "product": "${PRODUCT}",
  "version": "${VERSION}",
  "channel": "${CHANNEL}",
  "build_id": "${BUILD_ID}",
  "build_time": "${BUILD_TIME}",
  "git": {
    "branch": "${GIT_BRANCH}",
    "tag":    "${GIT_TAG}",
    "commit": "${GIT_SHA}",
    "author": "${GIT_AUTHOR}",
    "message": "${GIT_MSG}"
  },
  "jenkins": {
    "job":          "${JOB_NAME:-}",
    "build_number": ${BUILD_NUMBER:-0},
    "url":          "${BUILD_URL:-}"
  },
  "artifacts": ${artifacts_json},
  "symbols":   ${symbols_json}
}
EOF

# 拷贝测试 / 覆盖率报告
[[ -d build/coverage ]]   && cp -R build/coverage   "$PUBLISH_DIR/reports/"
find build -name "junit*.xml" -exec cp {} "$PUBLISH_DIR/reports/" \;

echo "✓ Package ready at: $PUBLISH_DIR"
ls -la "$PUBLISH_DIR"