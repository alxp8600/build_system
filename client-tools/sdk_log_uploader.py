#!/usr/bin/env python3
"""SDK 日志上传器（参考实现）

用法：
  python sdk_log_uploader.py \
      --endpoint https://sdk-portal.example.com \
      --product rtc-sdk --version 1.2.3 --platform android \
      --device-id $(cat /proc/sys/kernel/random/uuid) \
      --sdk-version 1.2.3-release \
      --log-file ./app.log

可由 SDK Native/Java/OC 层在 crash 后或定时调用本脚本对应的实现。
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
import time
import uuid
from pathlib import Path

import requests

from sdk_crypto import encrypt

DEFAULT_KEY_ID = os.environ.get("SDK_LOG_KEY_ID", "log-2024-01")


def load_key() -> bytes:
    """加载对称密钥。
    生产中应当：
      1) 调用 SDK 启动时从服务端拉取（HTTPS + mTLS）
      2) 或者由 SDK 通过 KMS SDK 解封 envelope
      3) 或编译期通过混淆/拆分嵌入二进制
    这里以环境变量演示。
    """
    raw = os.environ.get("SDK_LOG_KEY_HEX")
    if raw:
        return bytes.fromhex(raw)
    # 占位密钥（仅 dev）。生产严禁。
    return b"\x00" * 32


def make_aad(args, plaintext: bytes) -> dict:
    return {
        "product": args.product,
        "version": args.version,
        "platform": args.platform,
        "device_id": args.device_id,
        "user_id": args.user_id or "",
        "sdk_version": args.sdk_version,
        "occurred_at": int(args.occurred_at or time.time()),
        "key_id": DEFAULT_KEY_ID,
        "sha256_plain": hashlib.sha256(plaintext).hexdigest(),
    }


def upload(args, blob: bytes, aad: dict) -> None:
    url = args.endpoint.rstrip("/") + "/api/logs/upload"
    files = {"file": (f"log-{uuid.uuid4().hex}.enc", blob, "application/octet-stream")}
    headers = {"X-API-Key": args.api_key} if args.api_key else {}
    data = {
        "product": args.product,
        "version": args.version,
        "platform": args.platform,
        "device_id": args.device_id,
        "occurred_at": aad["occurred_at"],
    }
    if args.user_id: data["user_id"] = args.user_id
    if args.sdk_version: data["sdk_version"] = args.sdk_version
    data["aad_json"] = json.dumps(aad)
    r = requests.post(url, headers=headers, data=data, files=files, timeout=60)
    r.raise_for_status()
    print("OK:", r.json())


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--endpoint", required=True)
    ap.add_argument("--api-key", default=os.environ.get("SDK_PORTAL_API_KEY"))
    ap.add_argument("--product", required=True)
    ap.add_argument("--version", required=True)
    ap.add_argument("--platform", required=True)
    ap.add_argument("--device-id", required=True)
    ap.add_argument("--user-id", default=None)
    ap.add_argument("--sdk-version", default=None)
    ap.add_argument("--occurred-at", type=int, default=None)
    ap.add_argument("--log-file", required=True)
    args = ap.parse_args()

    plaintext = Path(args.log_file).read_bytes()
    if not plaintext:
        print("empty log file, skip", file=sys.stderr)
        return 0
    key = load_key()
    aad = make_aad(args, plaintext)
    blob = encrypt(plaintext, key, DEFAULT_KEY_ID, aad)
    print(f"plain={len(plaintext)}B encrypted={len(blob)}B ratio={len(blob)/max(1,len(plaintext)):.2f}")
    upload(args, blob, aad)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())