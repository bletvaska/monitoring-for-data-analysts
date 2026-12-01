"""Storage backends: S3-compatible object storage (RustFS) or a local folder for testing."""
from __future__ import annotations

from pathlib import Path
from typing import Protocol

from .config import STORAGE_LOCAL, STORAGE_S3, Settings


class Storage(Protocol):
    def put_text(self, key: str, text: str, content_type: str = "text/plain") -> None: ...

    def get_text(self, key: str) -> str | None: ...


class S3Storage:
    """Writes objects to an S3-compatible bucket. Credentials come from AWS_* environment variables."""

    def __init__(self, bucket: str, endpoint_url: str | None) -> None:
        import boto3
        from botocore.config import Config

        self._bucket = bucket
        self._client = boto3.client(
            "s3",
            endpoint_url=endpoint_url,
            config=Config(s3={"addressing_style": "path"}),
        )

    def put_text(self, key: str, text: str, content_type: str = "text/plain") -> None:
        self._client.put_object(
            Bucket=self._bucket, Key=key, Body=text.encode("utf-8"), ContentType=content_type
        )

    def get_text(self, key: str) -> str | None:
        try:
            response = self._client.get_object(Bucket=self._bucket, Key=key)
        except self._client.exceptions.NoSuchKey:
            return None
        return response["Body"].read().decode("utf-8")


class LocalStorage:
    """Writes objects as files under a local folder; keys become relative paths."""

    def __init__(self, root: str) -> None:
        self._root = Path(root)

    def put_text(self, key: str, text: str, content_type: str = "text/plain") -> None:
        path = self._root / key
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(text, encoding="utf-8")

    def get_text(self, key: str) -> str | None:
        path = self._root / key
        return path.read_text(encoding="utf-8") if path.exists() else None


def create_storage(settings: Settings) -> Storage:
    if settings.storage == STORAGE_S3:
        return S3Storage(settings.bucket, settings.s3_endpoint_url)
    if settings.storage == STORAGE_LOCAL:
        return LocalStorage(settings.local_root)
    raise ValueError(f"Unknown STORAGE '{settings.storage}', use '{STORAGE_S3}' or '{STORAGE_LOCAL}'")
