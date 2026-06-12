"""SDK 加密格式 - 客户端 / 服务端共用实现

简化版：使用对称 AES-256-GCM。先压缩(zstd 优先, 否则 gzip)再加密。
header 解析逻辑见 README。
"""
from __future__ import annotations

import gzip
import json
import os
import struct
from dataclasses import dataclass
from typing import Optional

from cryptography.hazmat.primitives.ciphers.aead import AESGCM

try:
    import zstandard as zstd  # type: ignore
    HAS_ZSTD = True
except ImportError:
    HAS_ZSTD = False

MAGIC = b"SDKE"
VERSION = 0x01
ALG_AES_GCM = 0x01
FLAG_ZSTD = 0x01
FLAG_GZIP = 0x02


@dataclass
class EnvelopeHeader:
    version: int
    alg: int
    flags: int
    key_id: str
    nonce: bytes
    aad: dict
    ct_len: int


def _compress(data: bytes) -> tuple[bytes, int]:
    if HAS_ZSTD:
        return zstd.ZstdCompressor(level=10).compress(data), FLAG_ZSTD
    return gzip.compress(data, compresslevel=6), FLAG_GZIP


def _decompress(data: bytes, flags: int) -> bytes:
    if flags & FLAG_ZSTD:
        if not HAS_ZSTD:
            raise RuntimeError("zstd payload but zstandard not installed")
        return zstd.ZstdDecompressor().decompress(data)
    if flags & FLAG_GZIP:
        return gzip.decompress(data)
    return data


def encrypt(
    plaintext: bytes,
    key: bytes,
    key_id: str,
    aad: dict,
) -> bytes:
    assert len(key) == 32, "key must be 32 bytes (AES-256)"
    compressed, comp_flag = _compress(plaintext)
    nonce = os.urandom(12)
    aad_bytes = json.dumps(aad, sort_keys=True, separators=(",", ":")).encode()
    aesgcm = AESGCM(key)
    ct = aesgcm.encrypt(nonce, compressed, aad_bytes)

    kid = key_id.encode()
    buf = bytearray()
    buf += MAGIC
    buf += bytes([VERSION, ALG_AES_GCM, comp_flag, 0])
    buf += bytes([len(kid)]) + kid
    buf += nonce
    buf += struct.pack(">H", len(aad_bytes)) + aad_bytes
    buf += struct.pack(">Q", len(ct))
    buf += ct
    return bytes(buf)


def parse_header(data: bytes) -> tuple[EnvelopeHeader, int, bytes]:
    if data[:4] != MAGIC:
        raise ValueError("bad magic, not SDK envelope")
    o = 4
    version, alg, flags, _ = data[o], data[o + 1], data[o + 2], data[o + 3]
    o += 4
    kid_len = data[o]; o += 1
    key_id = data[o:o + kid_len].decode(); o += kid_len
    nonce = data[o:o + 12]; o += 12
    aad_len = struct.unpack(">H", data[o:o + 2])[0]; o += 2
    aad_bytes = data[o:o + aad_len]; o += aad_len
    aad = json.loads(aad_bytes.decode())
    ct_len = struct.unpack(">Q", data[o:o + 8])[0]; o += 8
    return (
        EnvelopeHeader(version, alg, flags, key_id, nonce, aad, ct_len),
        o,
        aad_bytes,
    )


def decrypt(data: bytes, key_provider) -> tuple[bytes, EnvelopeHeader]:
    """key_provider: callable(key_id:str) -> 32-byte key"""
    header, body_off, aad_bytes = parse_header(data)
    ct = data[body_off:body_off + header.ct_len]
    key = key_provider(header.key_id)
    aesgcm = AESGCM(key)
    compressed = aesgcm.decrypt(header.nonce, ct, aad_bytes)
    return _decompress(compressed, header.flags), header