#!/usr/bin/env python3
"""sdkpkg - 离线工具

子命令：
  decrypt   解密一个 .enc 包到明文文件
  inspect   仅打印 envelope header / aad 信息，不解密
  pull      从 portal 下载日志/dump 后自动解密
  symbolize 简单 minidump 符号化（需要 breakpad minidump_stackwalk 已安装）

示例：
  sdkpkg decrypt crash.dmp.enc -o crash.dmp --key-hex deadbeef...
  sdkpkg inspect crash.dmp.enc
  sdkpkg pull --endpoint https://sdk-portal --token xxx --kind log --id 123 -o app.log
"""
from __future__ import annotations

import argparse
import hashlib
import json
import os
import sys
from pathlib import Path

import requests

# 允许从 cli 子目录直接 import 父目录的 sdk_crypto
sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
from sdk_crypto import decrypt, parse_header  # noqa: E402


def load_key_provider(args):
    keys: dict[str, bytes] = {}
    if args.key_hex:
        keys[args.key_id or "default"] = bytes.fromhex(args.key_hex)
    if args.keyring:
        with open(args.keyring) as f:
            for kid, hex_key in json.load(f).items():
                keys[kid] = bytes.fromhex(hex_key)

    def provider(kid: str) -> bytes:
        if kid in keys:
            return keys[kid]
        # 允许 --key-hex 作为默认 key (即使 key_id 不同)，方便测试
        if "default" in keys:
            return keys["default"]
        raise SystemExit(f"no key for key_id={kid}, use --key-hex or --keyring")
    return provider


def cmd_inspect(args):
    data = Path(args.input).read_bytes()
    header, body_off, _ = parse_header(data)
    print(f"version  : {header.version}")
    print(f"alg      : {header.alg}")
    print(f"flags    : {bin(header.flags)} (zstd={bool(header.flags & 1)}, gzip={bool(header.flags & 2)})")
    print(f"key_id   : {header.key_id}")
    print(f"ct_len   : {header.ct_len}")
    print(f"body_off : {body_off}")
    print("aad      :")
    print(json.dumps(header.aad, indent=2, ensure_ascii=False))


def cmd_decrypt(args):
    data = Path(args.input).read_bytes()
    plain, header = decrypt(data, load_key_provider(args))
    out = Path(args.output)
    out.write_bytes(plain)
    print(f"decrypted -> {out} ({len(plain)} bytes)")
    sha = hashlib.sha256(plain).hexdigest()
    if header.aad.get("sha256_plain") and header.aad["sha256_plain"] != sha:
        print("WARN: sha256 mismatch!")
    else:
        print(f"sha256_plain ok: {sha[:16]}…")


def cmd_pull(args):
    base = args.endpoint.rstrip("/")
    headers = {"Authorization": f"Bearer {args.token}"} if args.token else {}
    if args.api_key:
        headers["X-API-Key"] = args.api_key
    url = f"{base}/api/{args.kind}s/{args.id}/download/raw"
    r = requests.get(url, headers=headers, timeout=60)
    r.raise_for_status()
    tmp = Path(args.output + ".enc")
    tmp.write_bytes(r.content)
    print(f"raw downloaded -> {tmp} ({len(r.content)} bytes)")
    args.input = str(tmp)
    cmd_decrypt(args)


def cmd_symbolize(args):
    import subprocess
    cmd = ["minidump_stackwalk", args.dump, args.symbols_dir]
    print("$", " ".join(cmd))
    r = subprocess.run(cmd, capture_output=True, text=True)
    if r.returncode != 0:
        print(r.stderr, file=sys.stderr)
        sys.exit(r.returncode)
    if args.output:
        Path(args.output).write_text(r.stdout)
        print(f"symbolicated -> {args.output}")
    else:
        print(r.stdout)


def main() -> int:
    ap = argparse.ArgumentParser("sdkpkg")
    sub = ap.add_subparsers(dest="cmd", required=True)

    a = sub.add_parser("inspect"); a.add_argument("input")
    a.set_defaults(func=cmd_inspect)

    def add_key_args(p):
        p.add_argument("--key-hex", help="对称密钥 hex (32B)")
        p.add_argument("--key-id", help="对应的 key_id, 默认 default")
        p.add_argument("--keyring", help="JSON: {key_id: hex_key, ...}")

    b = sub.add_parser("decrypt"); b.add_argument("input"); b.add_argument("-o", "--output", required=True)
    add_key_args(b); b.set_defaults(func=cmd_decrypt)

    c = sub.add_parser("pull")
    c.add_argument("--endpoint", required=True)
    c.add_argument("--token"); c.add_argument("--api-key")
    c.add_argument("--kind", choices=["log", "dump"], required=True)
    c.add_argument("--id", required=True)
    c.add_argument("-o", "--output", required=True)
    add_key_args(c); c.set_defaults(func=cmd_pull)

    d = sub.add_parser("symbolize")
    d.add_argument("dump"); d.add_argument("symbols_dir")
    d.add_argument("-o", "--output")
    d.set_defaults(func=cmd_symbolize)

    args = ap.parse_args()
    args.func(args)
    return 0


if __name__ == "__main__":
    raise SystemExit(main())