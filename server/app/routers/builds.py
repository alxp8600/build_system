"""编译产物：CI 上传 + Web 查询/下载"""
import json
import os
import tempfile
from datetime import datetime
from fastapi import APIRouter, Depends, HTTPException, UploadFile, File, Form, Query, Request
from fastapi.responses import StreamingResponse
from sqlalchemy import select, and_, desc
from sqlalchemy.ext.asyncio import AsyncSession

from ..config import get_settings
from ..db import session_dependency
from ..models import Build, Artifact, Promotion, AuditLog, UploadSession
from ..schemas import (BuildInit, BuildInitOut, BuildOut, ArtifactInit,
                       BuildQuery, PromoteIn)
from ..security import current_user, require_role
from ..storage import get_storage
from ..utils import new_ulid, sha256_file, future, sign_url_token
from ..paths import build_artifact_path, latest_link, staging_upload_path

router = APIRouter(prefix="/api/builds", tags=["builds"])
settings = get_settings()
storage = get_storage()


def _full_version(b: BuildInit) -> str:
    base = f"{b.version}-{b.channel}.{b.build_id}"
    short = b.git_commit[:7] if b.git_commit else ""
    return f"{base}+{short}" if short else base


@router.post("/init", response_model=BuildInitOut)
async def init_build(payload: BuildInit,
                     db: AsyncSession = Depends(session_dependency),
                     user=Depends(require_role("ci", "admin"))):
    # 去重
    dup = (await db.execute(select(Build).where(and_(
        Build.product == payload.product,
        Build.version == payload.version,
        Build.channel == payload.channel,
        Build.build_id == payload.build_id,
    )))).scalar_one_or_none()
    if dup:
        raise HTTPException(409, f"build already exists: {dup.build_key}")

    build_key = new_ulid()
    full_ver = _full_version(payload)
    storage_dir = f"builds/{payload.product}/{payload.channel}/{payload.version}-{payload.build_id}"

    b = Build(
        build_key=build_key, product=payload.product, version=payload.version,
        channel=payload.channel, build_id=payload.build_id, full_version=full_ver,
        git_branch=payload.git_branch, git_tag=payload.git_tag, git_commit=payload.git_commit,
        git_author=payload.git_author, git_message=payload.git_message,
        jenkins_url=payload.jenkins_url, manifest=payload.manifest,
        storage_path=storage_dir, status="uploading",
    )
    db.add(b)

    sess_id = new_ulid()
    exp = future(settings.upload_session_ttl)
    db.add(UploadSession(
        session_id=sess_id, type="build",
        payload={"build_key": build_key, "actor": user["sub"]},
        expires_at=exp,
    ))
    db.add(AuditLog(actor=user["sub"], action="build.init", target=build_key,
                    extra={"product": payload.product, "version": full_ver}))
    await db.commit()
    return BuildInitOut(build_key=build_key, upload_session=sess_id, expires_at=exp)


@router.post("/{build_key}/artifact")
async def upload_artifact(build_key: str,
                          upload_session: str = Form(...),
                          meta_json: str = Form(...),
                          file: UploadFile = File(...),
                          db: AsyncSession = Depends(session_dependency),
                          user=Depends(require_role("ci", "admin"))):
    sess = (await db.execute(select(UploadSession).where(UploadSession.session_id == upload_session))).scalar_one_or_none()
    if not sess or sess.completed or sess.expires_at < datetime.utcnow():
        raise HTTPException(401, "invalid or expired upload session")
    if sess.payload.get("build_key") != build_key:
        raise HTTPException(403, "session mismatch")

    b = (await db.execute(select(Build).where(Build.build_key == build_key))).scalar_one_or_none()
    if not b:
        raise HTTPException(404, "build not found")

    meta = ArtifactInit.model_validate(json.loads(meta_json))
    rel_path = build_artifact_path(b.product, b.channel, b.version, b.build_id,
                                   meta.platform, meta.kind, meta.filename)

    # 落盘到临时，校验 sha256/size 后再 move 到正式位置
    tmp = tempfile.NamedTemporaryFile(delete=False)
    size = 0
    try:
        while True:
            chunk = await file.read(1 << 20)
            if not chunk:
                break
            tmp.write(chunk); size += len(chunk)
        tmp.close()
        if size != meta.size:
            raise HTTPException(400, f"size mismatch: got {size}, want {meta.size}")
        digest = sha256_file(tmp.name)
        if digest.lower() != meta.sha256.lower():
            raise HTTPException(400, "sha256 mismatch")
        storage.save(rel_path, tmp.name)
    finally:
        os.unlink(tmp.name)

    art = Artifact(
        build_id=b.id, kind=meta.kind, platform=meta.platform, arch=meta.arch,
        filename=meta.filename, storage_path=rel_path, size=size, sha256=digest,
    )
    db.add(art)
    db.add(AuditLog(actor=user["sub"], action="build.artifact", target=build_key,
                    extra={"file": meta.filename, "size": size}))
    await db.commit()
    return {"ok": True, "storage_path": rel_path, "sha256": digest}


@router.post("/{build_key}/finalize", response_model=BuildOut)
async def finalize(build_key: str,
                   upload_session: str = Form(...),
                   db: AsyncSession = Depends(session_dependency),
                   user=Depends(require_role("ci", "admin"))):
    sess = (await db.execute(select(UploadSession).where(UploadSession.session_id == upload_session))).scalar_one_or_none()
    if not sess or sess.payload.get("build_key") != build_key:
        raise HTTPException(401, "invalid session")
    b = (await db.execute(select(Build).where(Build.build_key == build_key))).scalar_one_or_none()
    if not b:
        raise HTTPException(404, "build not found")

    arts = (await db.execute(select(Artifact).where(Artifact.build_id == b.id))).scalars().all()
    if not arts:
        raise HTTPException(400, "no artifact uploaded")

    # 写 manifest.json
    manifest = {
        "build_key": b.build_key,
        "product": b.product, "version": b.version, "channel": b.channel,
        "build_id": b.build_id, "full_version": b.full_version,
        "git": {"branch": b.git_branch, "tag": b.git_tag, "commit": b.git_commit,
                "author": b.git_author, "message": b.git_message},
        "jenkins_url": b.jenkins_url,
        "finalized_at": datetime.utcnow().isoformat() + "Z",
        "artifacts": [
            {"kind": a.kind, "platform": a.platform, "arch": a.arch,
             "filename": a.filename, "path": a.storage_path,
             "size": a.size, "sha256": a.sha256} for a in arts
        ],
    }
    storage.save_bytes(f"{b.storage_path}/manifest.json",
                       json.dumps(manifest, indent=2, ensure_ascii=False).encode())

    b.status = "ready"
    b.finalized_at = datetime.utcnow()
    sess.completed = True

    # 维护 _latest 软索引（写一个 latest.json，指向当前 build_key）
    latest_meta = {"build_key": b.build_key, "full_version": b.full_version,
                   "updated_at": datetime.utcnow().isoformat() + "Z"}
    storage.save_bytes(f"{latest_link(b.product, b.channel)}/latest.json",
                       json.dumps(latest_meta).encode())

    db.add(AuditLog(actor=user["sub"], action="build.finalize", target=build_key))
    await db.commit()

    return BuildOut(
        build_key=b.build_key, product=b.product, version=b.version, channel=b.channel,
        build_id=b.build_id, full_version=b.full_version,
        git_branch=b.git_branch, git_tag=b.git_tag, git_commit=b.git_commit,
        status=b.status, created_at=b.created_at,
        artifacts=manifest["artifacts"],
    )


@router.get("", response_model=list[BuildOut])
async def list_builds(product: str | None = None, channel: str | None = None,
                      version: str | None = None, keyword: str | None = None,
                      page: int = 1, page_size: int = 20,
                      db: AsyncSession = Depends(session_dependency),
                      user=Depends(current_user)):
    q = select(Build)
    if product:  q = q.where(Build.product == product)
    if channel:  q = q.where(Build.channel == channel)
    if version:  q = q.where(Build.version == version)
    if keyword:
        like = f"%{keyword}%"
        q = q.where((Build.full_version.ilike(like)) | (Build.git_commit.ilike(like)) |
                    (Build.git_branch.ilike(like)) | (Build.git_message.ilike(like)))
    q = q.order_by(desc(Build.created_at)).limit(page_size).offset((page - 1) * page_size)
    rows = (await db.execute(q)).scalars().all()

    out = []
    for b in rows:
        arts = (await db.execute(select(Artifact).where(Artifact.build_id == b.id))).scalars().all()
        out.append(BuildOut(
            build_key=b.build_key, product=b.product, version=b.version, channel=b.channel,
            build_id=b.build_id, full_version=b.full_version,
            git_branch=b.git_branch, git_tag=b.git_tag, git_commit=b.git_commit,
            status=b.status, created_at=b.created_at,
            artifacts=[{"kind": a.kind, "platform": a.platform, "arch": a.arch,
                        "filename": a.filename, "size": a.size, "sha256": a.sha256,
                        "id": a.id} for a in arts],
        ))
    return out


@router.get("/{build_key}", response_model=BuildOut)
async def get_build(build_key: str,
                    db: AsyncSession = Depends(session_dependency),
                    user=Depends(current_user)):
    b = (await db.execute(select(Build).where(Build.build_key == build_key))).scalar_one_or_none()
    if not b:
        raise HTTPException(404, "not found")
    arts = (await db.execute(select(Artifact).where(Artifact.build_id == b.id))).scalars().all()
    return BuildOut(
        build_key=b.build_key, product=b.product, version=b.version, channel=b.channel,
        build_id=b.build_id, full_version=b.full_version,
        git_branch=b.git_branch, git_tag=b.git_tag, git_commit=b.git_commit,
        status=b.status, created_at=b.created_at,
        artifacts=[{"kind": a.kind, "platform": a.platform, "arch": a.arch,
                    "filename": a.filename, "size": a.size, "sha256": a.sha256,
                    "id": a.id} for a in arts],
    )


@router.get("/{build_key}/artifacts/{artifact_id}/download")
async def download_artifact(build_key: str, artifact_id: int,
                            db: AsyncSession = Depends(session_dependency),
                            user=Depends(current_user)):
    a = (await db.execute(select(Artifact).where(Artifact.id == artifact_id))).scalar_one_or_none()
    if not a:
        raise HTTPException(404, "artifact not found")
    db.add(AuditLog(actor=user["sub"], action="build.download", target=build_key,
                    extra={"file": a.filename}))
    await db.commit()
    return StreamingResponse(
        storage.open(a.storage_path),
        media_type="application/octet-stream",
        headers={"Content-Disposition": f'attachment; filename="{a.filename}"',
                 "X-SHA256": a.sha256, "X-Size": str(a.size)},
    )


@router.post("/{build_key}/promote", response_model=BuildOut)
async def promote(build_key: str, payload: PromoteIn,
                  db: AsyncSession = Depends(session_dependency),
                  user=Depends(require_role("release", "admin"))):
    """提测 → 线上：复制构建到新 channel，保持 build_id 不变。
    采取 hard-link 复用文件，节省空间。
    """
    src = (await db.execute(select(Build).where(Build.build_key == build_key))).scalar_one_or_none()
    if not src:
        raise HTTPException(404, "source build not found")
    if payload.to_channel == src.channel:
        raise HTTPException(400, "same channel")
    # release 升级要求审批人
    if payload.to_channel == "release" and not payload.approver:
        raise HTTPException(400, "approver required for release promotion")

    new_key = new_ulid()
    new_full_ver = f"{src.version}-{payload.to_channel}.{src.build_id}+{src.git_commit[:7]}"
    new_storage = f"builds/{src.product}/{payload.to_channel}/{src.version}-{src.build_id}"

    nb = Build(
        build_key=new_key, product=src.product, version=src.version,
        channel=payload.to_channel, build_id=src.build_id, full_version=new_full_ver,
        git_branch=src.git_branch, git_tag=src.git_tag, git_commit=src.git_commit,
        git_author=src.git_author, git_message=src.git_message,
        jenkins_url=src.jenkins_url, manifest=src.manifest,
        storage_path=new_storage, status="ready",
        promoted_from_id=src.id, finalized_at=datetime.utcnow(),
    )
    db.add(nb)
    await db.flush()

    arts = (await db.execute(select(Artifact).where(Artifact.build_id == src.id))).scalars().all()
    new_artifacts = []
    for a in arts:
        new_path = a.storage_path.replace(f"/{src.channel}/", f"/{payload.to_channel}/", 1)
        storage.link(a.storage_path, new_path)
        na = Artifact(
            build_id=nb.id, kind=a.kind, platform=a.platform, arch=a.arch,
            filename=a.filename, storage_path=new_path, size=a.size, sha256=a.sha256,
        )
        db.add(na)
        new_artifacts.append({"kind": a.kind, "platform": a.platform, "arch": a.arch,
                              "filename": a.filename, "size": a.size, "sha256": a.sha256})

    db.add(Promotion(build_id=nb.id, from_channel=src.channel, to_channel=payload.to_channel,
                     operator=user["sub"], approver=payload.approver, reason=payload.reason))
    db.add(AuditLog(actor=user["sub"], action="build.promote", target=build_key,
                    extra={"to": payload.to_channel, "new_key": new_key,
                           "approver": payload.approver, "reason": payload.reason}))

    # latest 指针
    storage.save_bytes(f"{latest_link(src.product, payload.to_channel)}/latest.json",
                       json.dumps({"build_key": new_key, "full_version": new_full_ver,
                                   "updated_at": datetime.utcnow().isoformat() + "Z"}).encode())
    await db.commit()

    return BuildOut(
        build_key=nb.build_key, product=nb.product, version=nb.version, channel=nb.channel,
        build_id=nb.build_id, full_version=nb.full_version,
        git_branch=nb.git_branch, git_tag=nb.git_tag, git_commit=nb.git_commit,
        status=nb.status, created_at=nb.created_at,
        artifacts=new_artifacts,
    )


@router.get("/latest/{product}/{channel}")
async def get_latest(product: str, channel: str,
                     db: AsyncSession = Depends(session_dependency),
                     user=Depends(current_user)):
    q = (await db.execute(select(Build).where(and_(
        Build.product == product, Build.channel == channel, Build.status == "ready"
    )).order_by(desc(Build.created_at)).limit(1))).scalar_one_or_none()
    if not q:
        raise HTTPException(404, "no build")
    return {"build_key": q.build_key, "full_version": q.full_version,
            "created_at": q.created_at}