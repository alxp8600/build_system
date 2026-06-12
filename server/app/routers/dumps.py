"""Crash Dump 上传 + 查询 + 符号化"""
import os
import json
import hashlib
import tempfile
import subprocess
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, Request, Query
from fastapi.responses import StreamingResponse
from sqlalchemy import select, and_, desc
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..db import session_dependency
from ..models import DumpRecord, Artifact, Build, AuditLog
from ..schemas import DumpUploadInit, UploadInitOut
from ..security import current_user, require_role, verify_client_signature
from ..storage import get_storage
from ..utils import new_ulid, future
from ..paths import dump_path
from ..crypto import KeyVault, decrypt_file, parse_header, CryptoError

router = APIRouter(prefix="/api/dumps", tags=["dumps"])
settings = get_settings()
storage = get_storage()
vault = KeyVault(settings.master_key_file)

CLIENT_HMAC_SECRET = os.environ.get("CLIENT_HMAC_SECRET", "client-shared-secret-demo")


def _signature_of(stack: str) -> str:
    """对崩溃堆栈做归一化哈希，用于聚类同种崩溃"""
    norm_lines = []
    for ln in stack.splitlines():
        s = ln.strip()
        if not s or s.startswith("#") is False and "0x" not in s:
            continue
        # 去掉地址、行号
        parts = s.split()
        keep = [p for p in parts if not p.startswith("0x") and not p.endswith(".so") is False]
        norm_lines.append(" ".join(keep[:3]))
        if len(norm_lines) >= 8:
            break
    return hashlib.sha1("\n".join(norm_lines).encode()).hexdigest()[:16]


# ---------- 客户端 SDK 上传 ----------
@router.post("/upload/init", response_model=UploadInitOut)
async def init_upload(req: Request,
                      db: AsyncSession = Depends(session_dependency)):
    body = await req.body()
    verify_client_signature(req, body, CLIENT_HMAC_SECRET)
    payload = DumpUploadInit.model_validate_json(body)

    record_id = new_ulid()
    rel = dump_path(payload.product, payload.occurred_at, record_id, payload.filename)

    rec = DumpRecord(
        record_id=record_id, product=payload.product,
        filename=payload.filename, storage_path=rel,
        size=payload.size, sha256=payload.sha256,
        device_id_hash=payload.device_id_hash, device_model=payload.device_model,
        os=payload.os, app_version=payload.app_version, sdk_version=payload.sdk_version,
        occurred_at=payload.occurred_at, status="uploading",
    )
    db.add(rec)
    await db.commit()
    return UploadInitOut(
        record_id=record_id,
        upload_url=f"/api/dumps/upload/{record_id}",
        headers={"Content-Type": "application/octet-stream"},
        expires_at=future(settings.upload_session_ttl),
    )


@router.put("/upload/{record_id}")
async def put_upload(record_id: str, req: Request,
                     db: AsyncSession = Depends(session_dependency)):
    rec = (await db.execute(select(DumpRecord).where(DumpRecord.record_id == record_id))).scalar_one_or_none()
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

        if total != rec.size or h.hexdigest().lower() != rec.sha256.lower():
            raise HTTPException(400, "size/sha256 mismatch")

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

    # 异步触发符号化（这里简化为同步尝试）
    try:
        await _symbolicate(rec, db)
    except Exception:
        pass
    return {"ok": True, "record_id": record_id}


async def _symbolicate(rec: DumpRecord, db: AsyncSession):
    """根据 sdk_version 找对应 symbols 包，调用 minidump_stackwalk / atos / breakpad"""
    if not rec.sdk_version:
        return
    # 先尝试根据 sdk_version 寻找匹配的 build
    b = (await db.execute(select(Build).where(Build.full_version == rec.sdk_version))).scalar_one_or_none()
    if not b:
        return
    sym = (await db.execute(select(Artifact).where(and_(
        Artifact.build_id == b.id, Artifact.kind == "symbol"
    )))).scalar_one_or_none()
    if not sym:
        return

    enc_path = storage.absolute(rec.storage_path)
    plain_fd, plain_path = tempfile.mkstemp(suffix=".dmp")
    os.close(plain_fd)
    try:
        decrypt_file(enc_path, plain_path, vault, rec.product,
                     aad=rec.product.encode() + b":" + rec.record_id.encode())

        sym_path = storage.absolute(sym.storage_path)
        # 优先使用 minidump_stackwalk（Breakpad）
        try:
            out = subprocess.run(
                ["minidump_stackwalk", plain_path, sym_path],
                capture_output=True, timeout=30, text=True
            )
            stack = out.stdout
        except FileNotFoundError:
            stack = "(minidump_stackwalk not installed; raw dump kept)\n"

        rec.stack_summary = stack[:8000]
        rec.crash_signature = _signature_of(stack)
        rec.symbolicated = True
        await db.commit()
    finally:
        try: os.unlink(plain_path)
        except: pass


# ---------- Web 查询 ----------
@router.get("")
async def list_dumps(product: str | None = None,
                     sdk_version: str | None = None,
                     app_version: str | None = None,
                     device_id_hash: str | None = None,
                     crash_signature: str | None = None,
                     date_from: datetime | None = None,
                     date_to: datetime | None = None,
                     keyword: str | None = None,
                     page: int = 1, page_size: int = 50,
                     db: AsyncSession = Depends(session_dependency),
                     user=Depends(current_user)):
    q = select(DumpRecord).where(DumpRecord.status == "active")
    if product:          q = q.where(DumpRecord.product == product)
    if sdk_version:      q = q.where(DumpRecord.sdk_version == sdk_version)
    if app_version:      q = q.where(DumpRecord.app_version == app_version)
    if device_id_hash:   q = q.where(DumpRecord.device_id_hash == device_id_hash)
    if crash_signature:  q = q.where(DumpRecord.crash_signature == crash_signature)
    if date_from:        q = q.where(DumpRecord.occurred_at >= date_from)
    if date_to:          q = q.where(DumpRecord.occurred_at <= date_to)
    if keyword:
        like = f"%{keyword}%"
        q = q.where((DumpRecord.filename.ilike(like)) | (DumpRecord.stack_summary.ilike(like)))
    q = q.order_by(desc(DumpRecord.created_at)).limit(page_size).offset((page - 1) * page_size)
    rows = (await db.execute(q)).scalars().all()
    return [{
        "record_id": r.record_id, "product": r.product, "filename": r.filename,
        "size": r.size, "device_model": r.device_model, "os": r.os,
        "app_version": r.app_version, "sdk_version": r.sdk_version,
        "occurred_at": r.occurred_at, "created_at": r.created_at,
        "symbolicated": r.symbolicated, "crash_signature": r.crash_signature,
        "stack_preview": (r.stack_summary or "")[:300],
        "issue_link": r.issue_link,
    } for r in rows]


@router.get("/stats/top")
async def top_crashes(product: str, days: int = 7,
                      db: AsyncSession = Depends(session_dependency),
                      user=Depends(current_user)):
    """按 crash_signature 聚类 Top N"""
    from sqlalchemy import func
    from datetime import timedelta
    since = datetime.utcnow() - timedelta(days=days)
    q = (select(DumpRecord.crash_signature,
                func.count().label("cnt"),
                func.max(DumpRecord.created_at).label("last_seen"))
         .where(and_(DumpRecord.product == product,
                     DumpRecord.created_at >= since,
                     DumpRecord.crash_signature.isnot(None)))
         .group_by(DumpRecord.crash_signature)
         .order_by(desc("cnt")).limit(50))
    rows = (await db.execute(q)).all()
    return [{"crash_signature": r[0], "count": r[1], "last_seen": r[2]} for r in rows]


@router.get("/{record_id}")
async def detail(record_id: str,
                 db: AsyncSession = Depends(session_dependency),
                 user=Depends(current_user)):
    r = (await db.execute(select(DumpRecord).where(DumpRecord.record_id == record_id))).scalar_one_or_none()
    if not r:
        raise HTTPException(404, "not found")
    return {
        "record_id": r.record_id, "product": r.product, "filename": r.filename,
        "size": r.size, "sha256": r.sha256, "storage_path": r.storage_path,
        "device_id_hash": r.device_id_hash, "device_model": r.device_model,
        "os": r.os, "app_version": r.app_version, "sdk_version": r.sdk_version,
        "occurred_at": r.occurred_at, "created_at": r.created_at,
        "symbolicated": r.symbolicated, "crash_signature": r.crash_signature,
        "stack_summary": r.stack_summary, "issue_link": r.issue_link,
    }


@router.post("/{record_id}/resymbolicate")
async def resymbolicate(record_id: str,
                        db: AsyncSession = Depends(session_dependency),
                        user=Depends(require_role("developer", "release", "admin"))):
    r = (await db.execute(select(DumpRecord).where(DumpRecord.record_id == record_id))).scalar_one_or_none()
    if not r:
        raise HTTPException(404, "not found")
    await _symbolicate(r, db)
    db.add(AuditLog(actor=user["sub"], action="dump.resymbolicate", target=record_id))
    await db.commit()
    return {"ok": True, "symbolicated": r.symbolicated,
            "crash_signature": r.crash_signature}


@router.get("/{record_id}/download/raw")
async def download_raw(record_id: str,
                       db: AsyncSession = Depends(session_dependency),
                       user=Depends(current_user)):
    r = (await db.execute(select(DumpRecord).where(DumpRecord.record_id == record_id))).scalar_one_or_none()
    if not r:
        raise HTTPException(404, "not found")
    db.add(AuditLog(actor=user["sub"], action="dump.download_raw", target=record_id))
    await db.commit()
    return StreamingResponse(storage.open(r.storage_path),
                             media_type="application/octet-stream",
                             headers={"Content-Disposition": f'attachment; filename="{r.filename}"'})


@router.get("/{record_id}/download/dmp")
async def download_dmp(record_id: str,
                       db: AsyncSession = Depends(session_dependency),
                       user=Depends(require_role("developer", "release", "admin"))):
    """下载解密后的 minidump 文件，配合 WinDbg/VS 本地分析"""
    r = (await db.execute(select(DumpRecord).where(DumpRecord.record_id == record_id))).scalar_one_or_none()
    if not r:
        raise HTTPException(404, "not found")

    in_path = storage.absolute(r.storage_path)
    out_fd, out_path = tempfile.mkstemp(suffix=".dmp")
    os.close(out_fd)
    try:
        decrypt_file(in_path, out_path, vault, r.product,
                     aad=r.product.encode() + b":" + r.record_id.encode())
    except CryptoError as e:
        try: os.unlink(out_path)
        except: pass
        raise HTTPException(500, f"decrypt failed: {e}")

    db.add(AuditLog(actor=user["sub"], action="dump.download_dmp", target=record_id))
    await db.commit()

    def iter_and_clean():
        try:
            with open(out_path, "rb") as f:
                while True:
                    chunk = f.read(64 * 1024)
                    if not chunk: break
                    yield chunk
        finally:
            try: os.unlink(out_path)
            except: pass

    out_name = (r.filename.rstrip(".enc").rstrip(".zst") or f"{r.record_id}.dmp")
    return StreamingResponse(iter_and_clean(), media_type="application/octet-stream",
                             headers={"Content-Disposition": f'attachment; filename="{out_name}"'})


@router.post("/{record_id}/link-issue")
async def link_issue(record_id: str, url: str = Query(...),
                     db: AsyncSession = Depends(session_dependency),
                     user=Depends(require_role("developer", "release", "admin"))):
    r = (await db.execute(select(DumpRecord).where(DumpRecord.record_id == record_id))).scalar_one_or_none()
    if not r:
        raise HTTPException(404, "not found")
    r.issue_link = url
    db.add(AuditLog(actor=user["sub"], action="dump.link_issue", target=record_id, extra={"url": url}))
    await db.commit()
    return {"ok": True}