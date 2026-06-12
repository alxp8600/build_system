"""服务器存储目录布局规则
对应 docs/01-storage-layout.md
"""
from datetime import datetime


def build_dir(product: str, channel: str, version: str, build_id: str) -> str:
    return f"builds/{product}/{channel}/{version}-{build_id}"


def build_artifact_path(product: str, channel: str, version: str, build_id: str,
                        platform: str, kind: str, filename: str) -> str:
    sub = {"package": "packages", "symbol": "symbols", "report": "reports"}[kind]
    return f"{build_dir(product, channel, version, build_id)}/{platform}/{sub}/{filename}"


def latest_link(product: str, channel: str) -> str:
    return f"builds/{product}/{channel}/_latest"


def log_path(product: str, occurred: datetime, record_id: str, filename: str) -> str:
    d = occurred or datetime.utcnow()
    return f"logs/{product}/{d:%Y/%m/%d}/{record_id}_{filename}"


def dump_path(product: str, occurred: datetime, record_id: str, filename: str) -> str:
    d = occurred or datetime.utcnow()
    return f"dumps/{product}/{d:%Y/%m/%d}/{record_id}_{filename}"


def staging_upload_path(session_id: str, filename: str) -> str:
    return f"_staging/{session_id}/{filename}"