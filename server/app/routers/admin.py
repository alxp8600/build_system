"""管理后台：用户管理、保留策略触发、审计日志查询"""
from datetime import datetime, timedelta
from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select, desc, and_
from sqlalchemy.ext.asyncio import AsyncSession
from ..db import session_dependency
from ..models import User, AuditLog, Build, LogRecord, DumpRecord
from ..security import current_user, require_role, hash_password
from ..storage import get_storage
from ..config import get_settings

router = APIRouter(prefix="/api/admin", tags=["admin"])
storage = get_storage()
settings = get_settings()


class UserCreate(BaseModel):
    email: str
    name: str
    role: str = "developer"
    password: str


@router.get("/users")
async def list_users(db: AsyncSession = Depends(session_dependency),
                     user=Depends(require_role("admin"))):
    rows = (await db.execute(select(User).order_by(User.id))).scalars().all()
    return [{"id": u.id, "email": u.email, "name": u.name, "role": u.role,
             "active": u.active, "created_at": u.created_at} for u in rows]


@router.post("/users")
async def create_user(payload: UserCreate,
                      db: AsyncSession = Depends(session_dependency),
                      user=Depends(require_role("admin"))):
    if (await db.execute(select(User).where(User.email == payload.email))).scalar_one_or_none():
        raise HTTPException(409, "email exists")
    u = User(email=payload.email, name=payload.name, role=payload.role,
            password_hash=hash_password(payload.password), active=True)
    db.add(u)
    db.add(AuditLog(actor=user["sub"], action="user.create", target=payload.email,
                    extra={"role": payload.role}))
    await db.commit()
    return {"ok": True}


@router.delete("/users/{user_id}")
async def disable_user(user_id: int,
                       db: AsyncSession = Depends(session_dependency),
                       user=Depends(require_role("admin"))):
    u = (await db.execute(select(User).where(User.id == user_id))).scalar_one_or_none()
    if not u:
        raise HTTPException(404, "not found")
    u.active = False
    db.add(AuditLog(actor=user["sub"], action="user.disable", target=u.email))
    await db.commit()
    return {"ok": True}


@router.get("/audit")
async def list_audit(action: str | None = None, actor: str | None = None,
                     page: int = 1, page_size: int = 100,
                     db: AsyncSession = Depends(session_dependency),
                     user=Depends(require_role("admin"))):
    q = select(AuditLog)
    if action: q = q.where(AuditLog.action == action)
    if actor:  q = q.where(AuditLog.actor == actor)
    q = q.order_by(desc(AuditLog.created_at)).limit(page_size).offset((page - 1) * page_size)
    rows = (await db.execute(q)).scalars().all()
    return [{"id": r.id, "actor": r.actor, "action": r.action, "target": r.target,
             "extra": r.extra, "created_at": r.created_at} for r in rows]


@router.post("/retention/run")
async def run_retention(db: AsyncSession = Depends(session_dependency),
                        user=Depends(require_role("admin"))):
    """手动触发保留策略清理（默认规则见 docs/05）：
       - dev 构建 > 30天 删除
       - test/staging 构建 > 180天 归档（这里仅打标）
       - release 永久保留
       - 日志 > 90天 删除
       - dump > 365天 删除
    """
    now = datetime.utcnow()
    stats = {"builds_deleted": 0, "logs_deleted": 0, "dumps_deleted": 0}

    # builds
    expired = (await db.execute(select(Build).where(and_(
        Build.channel == "dev", Build.created_at < now - timedelta(days=30)
    )))).scalars().all()
    for b in expired:
        from ..models import Artifact
        arts = (await db.execute(select(Artifact).where(Artifact.build_id == b.id))).scalars().all()
        for a in arts:
            try: storage.delete(a.storage_path)
            except: pass
        await db.delete(b)
        stats["builds_deleted"] += 1

    # logs
    old_logs = (await db.execute(select(LogRecord).where(
        LogRecord.created_at < now - timedelta(days=90)
    ))).scalars().all()
    for r in old_logs:
        try: storage.delete(r.storage_path)
        except: pass
        await db.delete(r)
        stats["logs_deleted"] += 1

    # dumps
    old_dumps = (await db.execute(select(DumpRecord).where(
        DumpRecord.created_at < now - timedelta(days=365)
    ))).scalars().all()
    for r in old_dumps:
        try: storage.delete(r.storage_path)
        except: pass
        await db.delete(r)
        stats["dumps_deleted"] += 1

    db.add(AuditLog(actor=user["sub"], action="retention.run", extra=stats))
    await db.commit()
    return stats


@router.get("/storage/stats")
async def storage_stats(db: AsyncSession = Depends(session_dependency),
                        user=Depends(require_role("admin"))):
    from sqlalchemy import func
    b_cnt = (await db.execute(select(func.count(Build.id)))).scalar()
    l_cnt = (await db.execute(select(func.count(LogRecord.id)))).scalar()
    d_cnt = (await db.execute(select(func.count(DumpRecord.id)))).scalar()
    l_size = (await db.execute(select(func.coalesce(func.sum(LogRecord.size), 0)))).scalar()
    d_size = (await db.execute(select(func.coalesce(func.sum(DumpRecord.size), 0)))).scalar()
    return {
        "builds": b_cnt, "logs": l_cnt, "dumps": d_cnt,
        "logs_size_bytes": int(l_size), "dumps_size_bytes": int(d_size),
        "storage_backend": settings.storage_backend,
    }