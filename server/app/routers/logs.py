"""客户端日志上传 + Web 查询/下载/在线解密预览"""
import os
import json
import hashlib
import tempfile
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Request, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select, and_, desc
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..db import session_dependency
from ..models import LogRecord, AuditLog
from ..schemas import LogUploadInit, UploadInitOut, LogQuery
from ..security import current_user, require_role, verify_client_signature
from ..storage import get_storage
from ..utils import new_ulid, sha256_file, future
from ..paths import log_path
from ..crypto import KeyVault, decrypt_file, decrypt_stream, parse_header, CryptoError

router = APIRouter(prefix="/api/logs", tags=["logs"])
settings = get_settings()
storage = get_storage()
vault = KeyVault(settings.master_key_file)

# 客户端共享密钥（与 SDK 编入的 key 对应），demo 写死，生产应从 KMS/配置读取
CLIENT_HMAC_SECRET = os.environ.get("CLIENT_HMAC_SECRET", "client-shared-secret-demo")


# ---------- 客户端 SDK 上传 ----------
@router.post("/upload/init", response_model=UploadInitOut)
async def init_upload(req: Request,
                      db: AsyncSession = Depends(session_dependency)):
    body = await req.body()
    verify_client_signature(req, body, CLIENT_HMAC_SECRET)
    payload = LogUploadInit.model_validate_json(body)

    record_id = new_ulid()
    rel = log_path(payload.product, payload.occurred_at, record_id, payload.filename)

    rec = LogRecord(
        record_id=record_id, product=payload.product, type=payload.type,
        filename=payload.filename, storage_path=rel,
        size=payload.size, sha256=payload.sha256,
        device_id_hash=payload.device_id_hash, device_model=payload.device_model,
        os=payload.os, app_version=payload.app_version, sdk_version=payload.sdk_version,
        user_id_hash=payload.user_id_hash, occurred_at=payload.occurred_at,
        tags=payload.tags, status="uploading",
    )
    db.add(rec)
    await db.commit()
    return UploadInitOut(
        record_id=record_id,
        upload_url=f"/api/logs/upload/{record_id}",
        headers={"Content-Type": "application/octet-stream"},
        expires_at=future(settings.upload_session_ttl),
    )


@router.put("/upload/{record_id}")
async def put_upload(record_id: str, req: Request,
                     db: AsyncSession = Depends(session_dependency)):
    rec = (await db.execute(select(LogRecord).where(LogRecord.record_id == record_id))).scalar_one_or_none()
    if not rec or rec.status != "uploading":
        raise HTTPException(404, "record not found or already uploaded")

    tmp = tempfile.NamedTemporaryFile(delete=False)
    total = 0
    h = hashlib.sha256()
    try:
        async for chunk in req.stream():
            if not chunk:
                continue
            tmp.write(chunk); h.update(chunk); total += len(chunk)
            if total > settings.upload_max_size:
                raise HTTPException(413, "file too large")
        tmp.close()

        if total != rec.size:
            raise HTTPException(400, "size mismatch")
        if h.hexdigest().lower() != rec.sha256.lower():
            raise HTTPException(400, "sha256 mismatch")

        # 简单头部检测
        with open(tmp.name, "rb") as f:
            head = f.read(100)
        try:
            parse_header(head)
        except CryptoError as e:
            raise HTTPException(400, f"invalid encrypted blob: {e}")

        storage.save(rec.storage_path, tmp.name)
    finally:
        os.unlink(tmp.name)

    rec.status = "active"
    await db.commit()
    return {"ok": True, "record_id": record_id}


# ---------- Web 查询 ----------
@router.get("")
async def list_logs(product: str | None = None,
                    sdk_version: str | None = None,
                    app_version: str | None = None,
                    device_id_hash: str | None = None,
                    date_from: datetime | None = None,
                    date_to: datetime | None = None,
                    keyword: str | None = None,
                    page: int = 1, page_size: int = 50,
                    db: AsyncSession = Depends(session_dependency),
                    user=Depends(current_user)):
    q = select(LogRecord).where(LogRecord.status == "active")
    if product:        q = q.where(LogRecord.product == product)
    if sdk_version:    q = q.where(LogRecord.sdk_version == sdk_version)
    if app_version:    q = q.where(LogRecord.app_version == app_version)
    if device_id_hash: q = q.where(LogRecord.device_id_hash == device_id_hash)
    if date_from:      q = q.where(LogRecord.occurred_at >= date_from)
    if date_to:        q = q.where(LogRecord.occurred_at <= date_to)
    if keyword:
        like = f"%{keyword}%"
        q = q.where((LogRecord.filename.ilike(like)) | (LogRecord.device_model.ilike(like)))
    q = q.order_by(desc(LogRecord.created_at)).limit(page_size).offset((page - 1) * page_size)
    rows = (await db.execute(q)).scalars().all()
    return [{
        "record_id": r.record_id, "product": r.product, "type": r.type,
        "filename": r.filename, "size": r.size, "sha256": r.sha256,
        "device_id_hash": r.device_id_hash, "device_model": r.device_model,
        "os": r.os, "app_version": r.app_version, "sdk_version": r.sdk_version,
        "occurred_at": r.occurred_at, "created_at": r.created_at, "tags": r.tags,
    } for r in rows]


@router.get("/{record_id}")
async def detail(record_id: str,
                 db: AsyncSession = Depends(session_dependency),
                 user=Depends(current_user)):
    r = (await db.execute(select(LogRecord).where(LogRecord.record_id == record_id))).scalar_one_or_none()
    if not r:
        raise HTTPException(404, "not found")
    return {
        "record_id": r.record_id, "product": r.product, "type": r.type,
        "filename": r.filename, "size": r.size, "sha256": r.sha256,
        "storage_path": r.storage_path,
        "device_id_hash": r.device_id_hash, "device_model": r.device_model,
        "os": r.os, "app_version": r.app_version, "sdk_version": r.sdk_version,
        "occurred_at": r.occurred_at, "created_at": r.created_at, "tags": r.tags,
    }


@router.get("/{record_id}/download/raw")
async def download_raw(record_id: str,
                       db: AsyncSession = Depends(session_dependency),
                       user=Depends(current_user)):
    """下载原始密文（保留给二次分析）"""
    r = (await db.execute(select(LogRecord).where(LogRecord.record_id == record_id))).scalar_one_or_none()
    if not r:
        raise HTTPException(404, "not found")
    db.add(AuditLog(actor=user["sub"], action="log.download_raw", target=record_id))
    await db.commit()
    return StreamingResponse(storage.open(r.storage_path),
                             media_type="application/octet-stream",
                             headers={"Content-Disposition": f'attachment; filename="{r.filename}"'})


@router.get("/{record_id}/download/plain")
async def download_plain(record_id: str,
                         db: AsyncSession = Depends(session_dependency),
                         user=Depends(require_role("developer", "release", "admin"))):
    """下载明文（解密+解压）"""
    r = (await db.execute(select(LogRecord).where(LogRecord.record_id == record_id))).scalar_one_or_none()
    if not r:
        raise HTTPException(404, "not found")

    db.add(AuditLog(actor=user["sub"], action="log.download_plain", target=record_id,
                    extra={"file": r.filename}))
    await db.commit()

    in_path = storage.absolute(r.storage_path)
    out_fd, out_path = tempfile.mkstemp()
    os.close(out_fd)
    try:
        decrypt_file(in_path, out_path, vault, r.product,
                     aad=r.product.encode() + b":" + r.record_id.encode())

        def iter_and_clean():
            try:
                with open(out_path, "rb") as f:
                    while True:
                        chunk = f.read(64 * 1024)
                        if not chunk:
                            break
                        yield chunk
            finally:
                try: os.unlink(out_path)
                except: pass

        out_name = r.filename.rstrip(".enc").rstrip(".zst") or (r.filename + ".log")
        return StreamingResponse(iter_and_clean(), media_type="text/plain; charset=utf-8",
                                 headers={"Content-Disposition": f'attachment; filename="{out_name}"'})
    except CryptoError as e:
        try: os.unlink(out_path)
        except: pass
        raise HTTPException(500, f"decrypt failed: {e}")


@router.get("/{record_id}/preview")
async def preview(record_id: str, tail: int = Query(200, ge=1, le=5000),
                  db: AsyncSession = Depends(session_dependency),
                  user=Depends(require_role("developer", "release", "admin"))):
    """在线预览：返回末尾 N 行明文"""
    r = (await db.execute(select(LogRecord).where(LogRecord.record_id == record_id))).scalar_one_or_none()
    if not r:
        raise HTTPException(404, "not found")
    in_path = storage.absolute(r.storage_path)
    try:
        # 全量解密到内存 → 取末尾 N 行
        out_fd, out_path = tempfile.mkstemp()
        os.close(out_fd)
        decrypt_file(in_path, out_path, vault, r.product,
                     aad=r.product.encode() + b":" + r.record_id.encode())
        with open(out_path, "rb") as f:
            data = f.read()
        os.unlink(out_path)
    except CryptoError as e:
        raise HTTPException(500, f"decrypt failed: {e}")

    text = data.decode("utf-8", errors="replace")
    lines = text.splitlines()
    db.add(AuditLog(actor=user["sub"], action="log.preview", target=record_id))
    await db.commit()
    return {"record_id": record_id, "total_lines": len(lines),
            "lines": lines[-tail:]}