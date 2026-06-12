"""加解密、文件头解析（与客户端 SDK 协议保持一致）

文件头格式：
  0    4   Magic "AVLG"
  4    1   Version (0x01)
  5    1   Algo   (0x01 = AES-256-GCM)
  6    1   Comp   (0x00 none / 0x01 zstd)
  7    1   Type   (0x01 log / 0x02 dump / 0x03 trace)
  8    12  Nonce
  20   32  Wrapped Session Key
  52   8   Product Key ID
  60   8   Plaintext size (uint64 LE)
  68   32  SHA-256(plaintext)
  100  N   Ciphertext
  100+N 16 GCM Tag
"""
import os
import struct
import hashlib
from pathlib import Path
from typing import Iterator
import zstandard as zstd
from cryptography.hazmat.primitives.ciphers.aead import AESGCM
from cryptography.hazmat.primitives import hashes, hmac
from cryptography.hazmat.primitives.kdf.hkdf import HKDF

HEADER_FIXED_SIZE = 100
MAGIC = b"AVLG"


class CryptoError(Exception):
    pass


def _hkdf(secret: bytes, salt: bytes, info: bytes, length: int = 32) -> bytes:
    return HKDF(algorithm=hashes.SHA256(), length=length, salt=salt, info=info).derive(secret)


class KeyVault:
    """简化版 KMS：从本地文件读 master key，派生 product key。
    生产环境替换为 Vault / 云 KMS 客户端。
    """
    def __init__(self, master_key_file: str):
        if not Path(master_key_file).exists():
            # dev 模式自动生成
            os.makedirs(os.path.dirname(master_key_file) or ".", exist_ok=True)
            with open(master_key_file, "wb") as f:
                f.write(os.urandom(32))
        with open(master_key_file, "rb") as f:
            self._master = f.read()
        if len(self._master) != 32:
            raise CryptoError("master key must be 32 bytes")

    def product_key(self, product: str, key_id: str) -> bytes:
        return _hkdf(self._master, salt=key_id.encode(), info=f"product:{product}".encode())


def parse_header(buf: bytes) -> dict:
    if len(buf) < HEADER_FIXED_SIZE:
        raise CryptoError("header too short")
    if buf[0:4] != MAGIC:
        raise CryptoError("bad magic")
    ver, algo, comp, ftype = buf[4], buf[5], buf[6], buf[7]
    if ver != 1 or algo != 1:
        raise CryptoError("unsupported version/algo")
    nonce = buf[8:20]
    wrapped_key = buf[20:52]
    product_key_id = buf[52:60].rstrip(b"\x00").decode("ascii", errors="replace")
    plaintext_size = struct.unpack("<Q", buf[60:68])[0]
    plain_sha = buf[68:100]
    return {
        "version": ver, "algo": algo, "comp": comp, "type": ftype,
        "nonce": nonce, "wrapped_key": wrapped_key,
        "product_key_id": product_key_id, "plaintext_size": plaintext_size,
        "plain_sha": plain_sha,
    }


def _unwrap_session_key(wrapped: bytes, product_key: bytes) -> bytes:
    """Session key 是 32B，用 product_key XOR HKDF 派生 (简化)
    生产可改为 AES-Key-Wrap (RFC 3394)。
    """
    mask = _hkdf(product_key, salt=wrapped[:16], info=b"session-key-wrap")
    # 这里 wrapped 由客户端按约定生成：wrapped = (session_key XOR mask) || hmac_tag(8B)
    if len(wrapped) != 32:
        raise CryptoError("wrapped key size != 32")
    enc, tag = wrapped[:24], wrapped[24:32]
    sk = bytes(a ^ b for a, b in zip(enc, mask[:24]))
    # 验签
    h = hmac.HMAC(product_key, hashes.SHA256())
    h.update(sk)
    if h.finalize()[:8] != tag:
        raise CryptoError("session key auth failed")
    # 补齐 32 字节（高 8 字节来自派生）
    return sk + mask[24:32]


def decrypt_file(in_path: str, out_path: str, vault: KeyVault, product: str,
                 aad: bytes | None = None) -> dict:
    """完整解密 + 解压；返回头部信息。"""
    with open(in_path, "rb") as f:
        header_buf = f.read(HEADER_FIXED_SIZE)
        meta = parse_header(header_buf)
        pkey = vault.product_key(product, meta["product_key_id"])
        skey = _unwrap_session_key(meta["wrapped_key"], pkey)

        ct_with_tag = f.read()

    aesgcm = AESGCM(skey)
    try:
        plain = aesgcm.decrypt(meta["nonce"], ct_with_tag, aad)
    except Exception as e:
        raise CryptoError(f"AES-GCM decrypt failed: {e}")

    if hashlib.sha256(plain).digest() != meta["plain_sha"]:
        raise CryptoError("plaintext sha256 mismatch")

    if meta["comp"] == 1:
        dctx = zstd.ZstdDecompressor()
        plain = dctx.decompress(plain)

    with open(out_path, "wb") as f:
        f.write(plain)
    meta["written"] = len(plain)
    return meta


def decrypt_stream(in_path: str, vault: KeyVault, product: str,
                   aad: bytes | None = None) -> Iterator[bytes]:
    """流式解密：用于 Web 在线预览。
    简化实现：一次解密在内存中，再分块吐出；大文件可改进为 chunked AES-GCM。
    """
    with open(in_path, "rb") as f:
        header_buf = f.read(HEADER_FIXED_SIZE)
        meta = parse_header(header_buf)
        pkey = vault.product_key(product, meta["product_key_id"])
        skey = _unwrap_session_key(meta["wrapped_key"], pkey)
        ct_with_tag = f.read()

    plain = AESGCM(skey).decrypt(meta["nonce"], ct_with_tag, aad)
    if meta["comp"] == 1:
        plain = zstd.ZstdDecompressor().decompress(plain)

    for i in range(0, len(plain), 64 * 1024):
        yield plain[i:i + 64 * 1024]


def encrypt_file(in_path: str, out_path: str, vault: KeyVault, product: str,
                 product_key_id: str, file_type: int = 1, compress: bool = True,
                 aad: bytes | None = None) -> None:
    """加密（主要供测试 / CLI 工具使用）"""
    with open(in_path, "rb") as f:
        data = f.read()
    plain_sha = hashlib.sha256(data).digest()
    plain_size = len(data)

    if compress:
        data = zstd.ZstdCompressor(level=19).compress(data)

    nonce = os.urandom(12)
    skey = os.urandom(32)
    ct_with_tag = AESGCM(skey).encrypt(nonce, data, aad)

    pkey = vault.product_key(product, product_key_id)
    # wrap session key
    mask = _hkdf(pkey, salt=nonce[:8] + b"\x00\x00\x00\x00\x00\x00\x00\x00"[:8],
                 info=b"session-key-wrap")
    enc = bytes(a ^ b for a, b in zip(skey[:24], mask[:24]))
    h = hmac.HMAC(pkey, hashes.SHA256()); h.update(skey)
    wrapped = enc + h.finalize()[:8]
    # 注意：解密 mask 派生用的 salt 是 wrapped[:16]，这里要保证一致 → 让 wrapped[:16] = enc[:16]
    # 简化协议：用 enc 自身的前 16 字节做 salt，重算 mask
    mask = _hkdf(pkey, salt=wrapped[:16], info=b"session-key-wrap")
    enc = bytes(a ^ b for a, b in zip(skey[:24], mask[:24]))
    wrapped = enc + h.finalize()[:8]  # tag 已被消费，但 hmac 重新计算
    h2 = hmac.HMAC(pkey, hashes.SHA256()); h2.update(skey)
    wrapped = enc + h2.finalize()[:8]

    header = bytearray(HEADER_FIXED_SIZE)
    header[0:4] = MAGIC
    header[4] = 1
    header[5] = 1
    header[6] = 1 if compress else 0
    header[7] = file_type
    header[8:20] = nonce
    header[20:52] = wrapped
    pkid_bytes = product_key_id.encode("ascii")[:8].ljust(8, b"\x00")
    header[52:60] = pkid_bytes
    header[60:68] = struct.pack("<Q", plain_size)
    header[68:100] = plain_sha

    with open(out_path, "wb") as f:
        f.write(bytes(header))
        f.write(ct_with_tag)