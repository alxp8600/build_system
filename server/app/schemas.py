"""Pydantic 模型 - 请求/响应"""
from datetime import datetime
from typing import Optional, Any
from pydantic import BaseModel, Field


# ---------- Auth ----------
class LoginIn(BaseModel):
    email: str
    password: str


class TokenOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    role: str
    name: str


# ---------- Build ----------
class BuildInit(BaseModel):
    product: str
    version: str
    channel: str = Field(pattern=r"^(dev|test|staging|release)$")
    build_id: str
    git_branch: Optional[str] = None
    git_tag: Optional[str] = None
    git_commit: str
    git_author: Optional[str] = None
    git_message: Optional[str] = None
    jenkins_url: Optional[str] = None
    manifest: dict[str, Any] = {}


class ArtifactInit(BaseModel):
    kind: str = Field(pattern=r"^(package|symbol|report)$")
    platform: str
    arch: Optional[str] = None
    filename: str
    size: int
    sha256: str


class BuildInitOut(BaseModel):
    build_key: str
    upload_session: str
    expires_at: datetime


class BuildFinalize(BaseModel):
    artifacts: list[dict]      # [{filename, sha256, size, storage_path}]


class BuildOut(BaseModel):
    build_key: str
    product: str
    version: str
    channel: str
    build_id: str
    full_version: str
    git_branch: Optional[str]
    git_tag: Optional[str]
    git_commit: str
    status: str
    created_at: datetime
    artifacts: list[dict] = []


class PromoteIn(BaseModel):
    to_channel: str
    reason: Optional[str] = None
    approver: Optional[str] = None


# ---------- Log/Dump ----------
class LogUploadInit(BaseModel):
    product: str
    type: str = Field(default="log", pattern=r"^(log|trace)$")
    filename: str
    size: int
    sha256: str
    device_id_hash: str
    device_model: Optional[str] = None
    os: Optional[str] = None
    app_version: Optional[str] = None
    sdk_version: Optional[str] = None
    user_id_hash: Optional[str] = None
    occurred_at: Optional[datetime] = None
    tags: list[str] = []


class DumpUploadInit(BaseModel):
    product: str
    filename: str
    size: int
    sha256: str
    device_id_hash: str
    device_model: Optional[str] = None
    os: Optional[str] = None
    app_version: Optional[str] = None
    sdk_version: Optional[str] = None
    occurred_at: Optional[datetime] = None


class UploadInitOut(BaseModel):
    record_id: str
    upload_url: str          # 客户端 PUT 该 URL
    headers: dict = {}
    expires_at: datetime


# ---------- Query ----------
class BuildQuery(BaseModel):
    product: Optional[str] = None
    channel: Optional[str] = None
    version: Optional[str] = None
    keyword: Optional[str] = None
    page: int = 1
    page_size: int = 20


class LogQuery(BaseModel):
    product: Optional[str] = None
    sdk_version: Optional[str] = None
    app_version: Optional[str] = None
    device_id_hash: Optional[str] = None
    date_from: Optional[datetime] = None
    date_to: Optional[datetime] = None
    keyword: Optional[str] = None
    page: int = 1
    page_size: int = 20


class DumpQuery(LogQuery):
    crash_signature: Optional[str] = None