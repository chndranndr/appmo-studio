from __future__ import annotations

from pathlib import Path
from typing import Any, Protocol


class ObjectStore(Protocol):
    """Abstract MIDI/artifact object storage backend (local disk or S3/Cloudflare R2)."""

    def put_bytes(self, key: str, data: bytes, content_type: str = "audio/midi") -> str: ...

    def get_bytes(self, uri_or_key: str) -> bytes: ...

    def exists(self, uri_or_key: str) -> bool: ...

    def local_path(self, uri_or_key: str) -> Path | None: ...


class LocalObjectStore:
    """Local filesystem storage for single-machine / desktop DAW plugin workflows."""

    def __init__(self, base_dir: Path) -> None:
        self.base_dir = Path(base_dir)
        self.base_dir.mkdir(parents=True, exist_ok=True)

    def _resolve(self, uri_or_key: str) -> Path:
        candidate = Path(uri_or_key)
        if candidate.is_absolute() or candidate.exists():
            return candidate
        return self.base_dir / uri_or_key

    def put_bytes(self, key: str, data: bytes, content_type: str = "audio/midi") -> str:
        _ = content_type
        dest = self.base_dir / key
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(data)
        return str(dest)

    def get_bytes(self, uri_or_key: str) -> bytes:
        return self._resolve(uri_or_key).read_bytes()

    def exists(self, uri_or_key: str) -> bool:
        return self._resolve(uri_or_key).is_file()

    def local_path(self, uri_or_key: str) -> Path | None:
        resolved = self._resolve(uri_or_key)
        return resolved if resolved.is_file() else None


class S3ObjectStore:
    """S3 / Cloudflare R2 compatible object store for multi-instance cloud deployments."""

    def __init__(
        self,
        *,
        bucket: str,
        endpoint_url: str | None = None,
        region: str = "auto",
        access_key_id: str | None = None,
        secret_access_key: str | None = None,
        key_prefix: str = "generations",
        client: Any | None = None,
    ) -> None:
        if not bucket:
            raise ValueError("S3ObjectStore requires a non-empty bucket name.")
        self.bucket = bucket
        self.endpoint_url = endpoint_url
        self.region = region
        self.key_prefix = key_prefix.strip("/")
        self._client = client
        self._access_key_id = access_key_id
        self._secret_access_key = secret_access_key

    def _get_client(self) -> Any:
        if self._client is not None:
            return self._client
        try:
            import boto3  # type: ignore[import-not-found]
        except ImportError as exc:
            raise RuntimeError(
                "S3/R2 storage requires boto3. Install with: uv sync --project services/api --extra s3"
            ) from exc

        kwargs: dict[str, Any] = {"region_name": self.region}
        if self.endpoint_url:
            kwargs["endpoint_url"] = self.endpoint_url
        if self._access_key_id and self._secret_access_key:
            kwargs["aws_access_key_id"] = self._access_key_id
            kwargs["aws_secret_access_key"] = self._secret_access_key
        self._client = boto3.client("s3", **kwargs)
        return self._client

    def _full_key(self, key: str) -> str:
        clean = key.lstrip("/")
        if self.key_prefix and not clean.startswith(f"{self.key_prefix}/"):
            return f"{self.key_prefix}/{clean}"
        return clean

    def _parse_uri(self, uri_or_key: str) -> tuple[str, str]:
        if uri_or_key.startswith("s3://"):
            remainder = uri_or_key.removeprefix("s3://")
            bucket, _, key = remainder.partition("/")
            return bucket or self.bucket, key
        return self.bucket, self._full_key(uri_or_key)

    def put_bytes(self, key: str, data: bytes, content_type: str = "audio/midi") -> str:
        full_key = self._full_key(key)
        client = self._get_client()
        client.put_object(
            Bucket=self.bucket,
            Key=full_key,
            Body=data,
            ContentType=content_type,
        )
        return f"s3://{self.bucket}/{full_key}"

    def get_bytes(self, uri_or_key: str) -> bytes:
        bucket, key = self._parse_uri(uri_or_key)
        client = self._get_client()
        resp = client.get_object(Bucket=bucket, Key=key)
        body = resp["Body"]
        return body.read() if hasattr(body, "read") else bytes(body)

    def exists(self, uri_or_key: str) -> bool:
        bucket, key = self._parse_uri(uri_or_key)
        client = self._get_client()
        try:
            client.head_object(Bucket=bucket, Key=key)
            return True
        except Exception as exc:
            # Handle botocore ClientError (404 / NoSuchKey) or mock KeyError/FileNotFoundError
            code = getattr(exc, "response", {}).get("Error", {}).get("Code")
            if code in {"404", "NoSuchKey", "NotFound"} or isinstance(
                exc, (KeyError, FileNotFoundError)
            ):
                return False
            raise

    def local_path(self, uri_or_key: str) -> Path | None:
        _ = uri_or_key
        return None


def create_object_store(
    *,
    backend: str,
    generations_dir: Path,
    s3_bucket: str | None = None,
    s3_endpoint_url: str | None = None,
    s3_region: str = "auto",
    s3_access_key_id: str | None = None,
    s3_secret_access_key: str | None = None,
    s3_key_prefix: str = "generations",
) -> ObjectStore:
    normalized = backend.strip().lower()
    if normalized == "s3":
        if not s3_bucket:
            raise ValueError("STORAGE_BACKEND=s3 requires S3_BUCKET to be set.")
        return S3ObjectStore(
            bucket=s3_bucket,
            endpoint_url=s3_endpoint_url,
            region=s3_region,
            access_key_id=s3_access_key_id,
            secret_access_key=s3_secret_access_key,
            key_prefix=s3_key_prefix,
        )
    if normalized == "local":
        return LocalObjectStore(generations_dir)
    raise ValueError(f"Unsupported storage_backend '{backend}'. Expected 'local' or 's3'.")
