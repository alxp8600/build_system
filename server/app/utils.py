"""通用工具：ULID、SHA256、签名 URL 等"""
import os
import time
import hmac
import base64
import hashlib
import secrets
from datetime import datetime, timedelta


# ---------- ULID 简版（时间有序 26 字符） ----------
_CROCKFORD = "0123456789ABCDEFGHJKMNPQRSTVWXYZ"


def new_ulid() -> str:
    ts = int(time.time() * 1000)
    rand = secrets.token_bytes(10)
    val = ts.to_bytes(6, "big") + rand
    bits = int.from_bytes(val, "big")
    out = ""
    for _ in range(26):
        out = _CROCKFORD[bits & 0x1F] + out
        bits >>= 5
    return out


def sha256_file(path: str, chunk: int = 1 << 20) -> str:
    h = hashlib.sha256()
    with open(path, "rb") as f:
        while True:
            data = f.read(chunk)
            if not data:
                break
            h.update(data)
    return h.hexdigest()


# ---------- 一次性下载/上传签名（本地存储用） ----------
def sign_url_token(secret: str, path: str, action: str = "GET",
                   expires_in: int = 600, user: str = "") -> str:
    exp = int(time.time()) + expires_in
    msg = f"{action}\n{path}\n{exp}\n{user}".encode()
    sig = hmac.new(secret.encode(), msg, hashlib.sha256).digest()
    token = base64.urlsafe_b64encode(
        exp.to_bytes(8, "big") + len(user).to_bytes(1, "big") + user.encode() + sig
    ).decode().rstrip("=")
    return token


def verify_url_token(secret: str, path: str, action: str, token: str) -> str | None:
    try:
        raw = base64.urlsafe_b64decode(token + "=" * (-len(token) % 4))
        exp = int.from_bytes(raw[:8], "big")
        ulen = raw[8]
        user = raw[9:9 + ulen].decode()
        sig = raw[9 + ulen:]
        if exp < int(time.time()):
            return None
        msg = f"{action}\n{path}\n{exp}\n{user}".encode()
        if not hmac.compare_digest(sig, hmac.new(secret.encode(), msg, hashlib.sha256).digest()):
            return None
        return user or "anonymous"
    except Exception:
        return None


def future(seconds: int) -> datetime:
    return datetime.utcnow() + timedelta(seconds=seconds)