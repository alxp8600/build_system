"""存储抽象：本地 / MinIO 二选一"""
import os
import shutil
from pathlib import Path
from typing import Iterator
from .config import get_settings

settings = get_settings()


class StorageBackend:
    def save(self, rel_path: str, src_path: str) -> None: ...
    def save_bytes(self, rel_path: str, data: bytes) -> None: ...
    def open(self, rel_path: str) -> Iterator[bytes]: ...
    def absolute(self, rel_path: str) -> str: ...
    def exists(self, rel_path: str) -> bool: ...
    def delete(self, rel_path: str) -> None: ...
    def move(self, src_rel: str, dst_rel: str) -> None: ...
    def link(self, src_rel: str, dst_rel: str) -> None: ...
    def signed_url(self, rel_path: str, method: str, expires: int) -> str: ...


class LocalStorage(StorageBackend):
    def __init__(self, root: str):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)

    def _full(self, rel: str) -> Path:
        p = (self.root / rel).resolve()
        if not str(p).startswith(str(self.root.resolve())):
            raise PermissionError("path traversal")
        return p

    def absolute(self, rel: str) -> str:
        return str(self._full(rel))

    def save(self, rel: str, src: str) -> None:
        dst = self._full(rel)
        dst.parent.mkdir(parents=True, exist_ok=True)
        shutil.copyfile(src, dst)

    def save_bytes(self, rel: str, data: bytes) -> None:
        dst = self._full(rel)
        dst.parent.mkdir(parents=True, exist_ok=True)
        dst.write_bytes(data)

    def open(self, rel: str) -> Iterator[bytes]:
        with open(self._full(rel), "rb") as f:
            while True:
                chunk = f.read(64 * 1024)
                if not chunk:
                    break
                yield chunk

    def exists(self, rel: str) -> bool:
        return self._full(rel).exists()

    def delete(self, rel: str) -> None:
        p = self._full(rel)
        if p.is_file():
            p.unlink()

    def move(self, src_rel: str, dst_rel: str) -> None:
        s, d = self._full(src_rel), self._full(dst_rel)
        d.parent.mkdir(parents=True, exist_ok=True)
        shutil.move(s, d)

    def link(self, src_rel: str, dst_rel: str) -> None:
        s, d = self._full(src_rel), self._full(dst_rel)
        d.parent.mkdir(parents=True, exist_ok=True)
        try:
            os.link(s, d)        # 硬链接（同卷）
        except OSError:
            shutil.copyfile(s, d)

    def signed_url(self, rel: str, method: str, expires: int) -> str:
        # 本地模式由 Nginx 暴露：/files/<rel>?token=...
        return f"/files/{rel}"


class MinioStorage(StorageBackend):
    def __init__(self):
        from minio import Minio
        self.client = Minio(
            settings.minio_endpoint,
            access_key=settings.minio_access_key,
            secret_key=settings.minio_secret_key,
            secure=settings.minio_secure,
        )
        self.bucket = settings.minio_bucket
        if not self.client.bucket_exists(self.bucket):
            self.client.make_bucket(self.bucket)

    def absolute(self, rel: str) -> str:
        return f"s3://{self.bucket}/{rel}"

    def save(self, rel: str, src: str) -> None:
        self.client.fput_object(self.bucket, rel, src)

    def save_bytes(self, rel: str, data: bytes) -> None:
        import io
        self.client.put_object(self.bucket, rel, io.BytesIO(data), len(data))

    def open(self, rel: str) -> Iterator[bytes]:
        resp = self.client.get_object(self.bucket, rel)
        try:
            for chunk in resp.stream(64 * 1024):
                yield chunk
        finally:
            resp.close(); resp.release_conn()

    def exists(self, rel: str) -> bool:
        try:
            self.client.stat_object(self.bucket, rel); return True
        except Exception:
            return False

    def delete(self, rel: str) -> None:
        self.client.remove_object(self.bucket, rel)

    def move(self, src_rel: str, dst_rel: str) -> None:
        from minio.commonconfig import CopySource
        self.client.copy_object(self.bucket, dst_rel, CopySource(self.bucket, src_rel))
        self.delete(src_rel)

    def link(self, src_rel: str, dst_rel: str) -> None:
        from minio.commonconfig import CopySource
        self.client.copy_object(self.bucket, dst_rel, CopySource(self.bucket, src_rel))

    def signed_url(self, rel: str, method: str = "GET", expires: int = 600) -> str:
        from datetime import timedelta
        if method == "GET":
            return self.client.presigned_get_object(self.bucket, rel, expires=timedelta(seconds=expires))
        else:
            return self.client.presigned_put_object(self.bucket, rel, expires=timedelta(seconds=expires))


def get_storage() -> StorageBackend:
    if settings.storage_backend == "minio":
        return MinioStorage()
    return LocalStorage(settings.storage_root)