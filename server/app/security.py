"""认证、令牌、签名校验"""
import time
import hmac
import hashlib
from typing import Optional
from fastapi import Depends, HTTPException, status, Request
from fastapi.security import OAuth2PasswordBearer
from jose import jwt, JWTError
from passlib.context import CryptContext
from .config import get_settings

settings = get_settings()
pwd = CryptContext(schemes=["bcrypt"], deprecated="auto")
oauth2 = OAuth2PasswordBearer(tokenUrl="/api/auth/login", auto_error=False)


def hash_password(p: str) -> str: return pwd.hash(p)
def verify_password(p: str, h: str) -> bool: return pwd.verify(p, h)


def create_token(sub: str, role: str, extra: dict | None = None) -> str:
    now = int(time.time())
    payload = {
        "sub": sub, "role": role, "iat": now,
        "exp": now + settings.jwt_expire_minutes * 60,
        **(extra or {}),
    }
    return jwt.encode(payload, settings.jwt_secret, algorithm=settings.jwt_algorithm)


def decode_token(token: str) -> dict:
    try:
        return jwt.decode(token, settings.jwt_secret, algorithms=[settings.jwt_algorithm])
    except JWTError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, f"invalid token: {e}")


async def current_user(token: Optional[str] = Depends(oauth2)) -> dict:
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "missing token")
    return decode_token(token)


def require_role(*roles: str):
    async def _dep(user: dict = Depends(current_user)) -> dict:
        if user.get("role") not in roles and user.get("role") != "admin":
            raise HTTPException(status.HTTP_403_FORBIDDEN, "forbidden")
        return user
    return _dep


# ---------- 客户端 HMAC 签名校验（上传日志/dump 时使用） ----------

def verify_client_signature(req: Request, body: bytes, secret: str) -> None:
    """
    Header:
      X-Timestamp: unix ms
      X-Nonce:     16B hex
      X-Signature: hex(hmac_sha256(secret, METHOD\nPATH\nTS\nNONCE\nSHA256(BODY)))
    """
    ts = req.headers.get("x-timestamp")
    nonce = req.headers.get("x-nonce")
    sig = req.headers.get("x-signature")
    if not (ts and nonce and sig):
        raise HTTPException(401, "missing signature headers")

    try:
        ts_i = int(ts)
    except ValueError:
        raise HTTPException(401, "bad timestamp")
    if abs(int(time.time() * 1000) - ts_i) > 5 * 60 * 1000:
        raise HTTPException(401, "timestamp skew")

    body_sha = hashlib.sha256(body).hexdigest()
    msg = f"{req.method}\n{req.url.path}\n{ts}\n{nonce}\n{body_sha}".encode()
    expect = hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()
    if not hmac.compare_digest(expect, sig):
        raise HTTPException(401, "bad signature")