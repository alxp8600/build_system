"""ORM 模型 - 基于 SQLAlchemy 2.x"""
from datetime import datetime
from sqlalchemy import (
    String, Integer, BigInteger, DateTime, Text, JSON, ForeignKey, Boolean,
    Index, UniqueConstraint, func
)
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    pass


class User(Base):
    __tablename__ = "users"
    id: Mapped[int] = mapped_column(primary_key=True)
    email: Mapped[str] = mapped_column(String(255), unique=True, index=True)
    name: Mapped[str] = mapped_column(String(128))
    role: Mapped[str] = mapped_column(String(32), default="developer")
    password_hash: Mapped[str] = mapped_column(String(255))
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class Build(Base):
    __tablename__ = "builds"
    id: Mapped[int] = mapped_column(primary_key=True)
    build_key: Mapped[str] = mapped_column(String(64), unique=True, index=True)   # ULID
    product: Mapped[str] = mapped_column(String(64), index=True)
    version: Mapped[str] = mapped_column(String(64), index=True)
    channel: Mapped[str] = mapped_column(String(32), index=True)
    build_id: Mapped[str] = mapped_column(String(32))   # b1024
    full_version: Mapped[str] = mapped_column(String(128))
    git_branch: Mapped[str | None] = mapped_column(String(255))
    git_tag: Mapped[str | None] = mapped_column(String(128))
    git_commit: Mapped[str] = mapped_column(String(40))
    git_author: Mapped[str | None] = mapped_column(String(128))
    git_message: Mapped[str | None] = mapped_column(Text)
    jenkins_url: Mapped[str | None] = mapped_column(String(512))
    manifest: Mapped[dict] = mapped_column(JSON)
    storage_path: Mapped[str] = mapped_column(String(512))
    status: Mapped[str] = mapped_column(String(32), default="uploading")
    promoted_from_id: Mapped[int | None] = mapped_column(ForeignKey("builds.id"))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)
    finalized_at: Mapped[datetime | None] = mapped_column(DateTime)

    artifacts: Mapped[list["Artifact"]] = relationship(back_populates="build", cascade="all,delete")

    __table_args__ = (
        UniqueConstraint("product", "version", "channel", "build_id", name="uq_build_identity"),
        Index("ix_build_query", "product", "channel", "created_at"),
    )


class Artifact(Base):
    __tablename__ = "artifacts"
    id: Mapped[int] = mapped_column(primary_key=True)
    build_id: Mapped[int] = mapped_column(ForeignKey("builds.id", ondelete="CASCADE"), index=True)
    kind: Mapped[str] = mapped_column(String(16))      # package | symbol | report
    platform: Mapped[str] = mapped_column(String(16))
    arch: Mapped[str | None] = mapped_column(String(32))
    filename: Mapped[str] = mapped_column(String(255))
    storage_path: Mapped[str] = mapped_column(String(512))
    size: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())

    build: Mapped[Build] = relationship(back_populates="artifacts")


class Promotion(Base):
    __tablename__ = "promotions"
    id: Mapped[int] = mapped_column(primary_key=True)
    build_id: Mapped[int] = mapped_column(ForeignKey("builds.id"), index=True)
    from_channel: Mapped[str] = mapped_column(String(32))
    to_channel: Mapped[str] = mapped_column(String(32))
    operator: Mapped[str] = mapped_column(String(128))
    approver: Mapped[str | None] = mapped_column(String(128))
    reason: Mapped[str | None] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class LogRecord(Base):
    __tablename__ = "logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    record_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    product: Mapped[str] = mapped_column(String(64), index=True)
    type: Mapped[str] = mapped_column(String(16))        # log | trace
    filename: Mapped[str] = mapped_column(String(255))
    storage_path: Mapped[str] = mapped_column(String(512))
    size: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    device_id_hash: Mapped[str] = mapped_column(String(32), index=True)
    device_model: Mapped[str | None] = mapped_column(String(64))
    os: Mapped[str | None] = mapped_column(String(64))
    app_version: Mapped[str | None] = mapped_column(String(64), index=True)
    sdk_version: Mapped[str | None] = mapped_column(String(128), index=True)
    user_id_hash: Mapped[str | None] = mapped_column(String(32))
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    tags: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(32), default="active")
    retained_until: Mapped[datetime | None] = mapped_column(DateTime)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)


class DumpRecord(Base):
    __tablename__ = "dumps"
    id: Mapped[int] = mapped_column(primary_key=True)
    record_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    product: Mapped[str] = mapped_column(String(64), index=True)
    filename: Mapped[str] = mapped_column(String(255))
    storage_path: Mapped[str] = mapped_column(String(512))
    size: Mapped[int] = mapped_column(BigInteger)
    sha256: Mapped[str] = mapped_column(String(64))
    device_id_hash: Mapped[str] = mapped_column(String(32), index=True)
    device_model: Mapped[str | None] = mapped_column(String(64))
    os: Mapped[str | None] = mapped_column(String(64))
    app_version: Mapped[str | None] = mapped_column(String(64))
    sdk_version: Mapped[str | None] = mapped_column(String(128), index=True)
    occurred_at: Mapped[datetime | None] = mapped_column(DateTime, index=True)
    symbolicated: Mapped[bool] = mapped_column(Boolean, default=False)
    stack_summary: Mapped[str | None] = mapped_column(Text)
    crash_signature: Mapped[str | None] = mapped_column(String(64), index=True)   # 用于聚类
    issue_link: Mapped[str | None] = mapped_column(String(255))
    status: Mapped[str] = mapped_column(String(32), default="active")
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)


class UploadSession(Base):
    __tablename__ = "upload_sessions"
    id: Mapped[int] = mapped_column(primary_key=True)
    session_id: Mapped[str] = mapped_column(String(64), unique=True, index=True)
    type: Mapped[str] = mapped_column(String(16))     # build | log | dump
    payload: Mapped[dict] = mapped_column(JSON)
    expires_at: Mapped[datetime] = mapped_column(DateTime)
    completed: Mapped[bool] = mapped_column(Boolean, default=False)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now())


class AuditLog(Base):
    __tablename__ = "audit_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    actor: Mapped[str] = mapped_column(String(128), index=True)
    action: Mapped[str] = mapped_column(String(64), index=True)
    target: Mapped[str | None] = mapped_column(String(255))
    ip: Mapped[str | None] = mapped_column(String(64))
    user_agent: Mapped[str | None] = mapped_column(String(255))
    extra: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, server_default=func.now(), index=True)