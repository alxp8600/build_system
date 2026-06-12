#!/usr/bin/env python3
"""SDK 崩溃 Dump 上传器（参考实现）

用法：
  python sdk_dump_uploader.py \
      --endpoint https://sdk-portal.example.com \
      --product rtc-sdk --version 1.2.3 --platform windows \
      --device-id <UUID> --build-id 5678 \
      --dump-file ./crash.dmp --log-file ./crash.log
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

DEFAULT_KEY_ID = os.environ.get("SDK_DUMP_KEY_ID", "dump-2024-01")


def load_key() -> bytes:
    raw = os.environ.get("SDK_DUMP_KEY_HEX")
    return bytes.fromhex(raw) if raw else b"\x00" * 32


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--endpoint", required=True)
    ap.add_argument("--api-key", default=os.environ.get("SDK_PORTAL_API_KEY"))
    ap.add_argument("--product", required=True)
    ap.add_argument("--version", required=True)
    ap.add_argument("--platform", required=True)
    ap.add_argument("--device-id", required=True)
    ap.add_argument("--user-id", default=None)
    ap.add_argument("--build-id", default=None)
    ap.add_argument("--occurred-at", type=int, default=None)
    ap.add_argument("--dump-file", required=True)
    ap.add_argument("--log-file", default=None, help="可选附带的崩溃前后日志")
    args = ap.parse_args()

    dump_bytes = Path(args.dump_file).read_bytes()
    if args.log_file and Path(args.log_file).exists():
        log_bytes = Path(args.log_file).read_bytes()
        # 与 dump 一起打包成简单 tar 风格 (header + length + body)*N
        from io import BytesIO
        import tarfile
        bio = BytesIO()
        with tarfile.open(fileobj=bio, mode="w") as tar:
            for name, content in [("crash.dmp", dump_bytes), ("crash.log", log_bytes)]:
                info = tarfile.TarInfo(name=name); info.size = len(content)
                tar.addfile(info, BytesIO(content))
        plaintext = bio.getvalue()
        bundle_hint = "tar"
    else:
        plaintext = dump_bytes
        bundle_hint = "raw"

    aad = {
        "product": args.product,
        "version": args.version,
        "platform": args.platform,
        "device_id": args.device_id,
        "user_id": args.user_id or "",
        "build_id": args.build_id or "",
        "occurred_at": int(args.occurred_at or time.time()),
        "key_id": DEFAULT_KEY_ID,
        "bundle": bundle_hint,
        "sha256_plain": hashlib.sha256(plaintext).hexdigest(),
    }

    blob = encrypt(plaintext, load_key(), DEFAULT_KEY_ID, aad)
    print(f"plain={len(plaintext)}B encrypted={len(blob)}B")

    url = args.endpoint.rstrip("/") + "/api/dumps/upload"
    files = {"file": (f"dump-{uuid.uuid4().hex}.enc", blob, "application/octet-stream")}
    headers = {"X-API-Key": args.api_key} if args.api_key else {}
    data = {
        "product": args.product, "version": args.version, "platform": args.platform,
        "device_id": args.device_id, "occurred_at": aad["occurred_at"],
        "aad_json": json.dumps(aad),
    }
    if args.user_id: data["user_id"] = args.user_id
    if args.build_id: data["build_id"] = args.build_id

    r = requests.post(url, headers=headers, data=data, files=files, timeout=120)
    r.raise_for_status()
    print("OK:", r.json())
    return 0


if __name__ == "__main__":
    raise SystemExit(main())