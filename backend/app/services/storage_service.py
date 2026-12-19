import base64
import uuid
from pathlib import Path
from typing import Optional

from app.core.config import get_settings

settings = get_settings()


class StorageService:
    """Private attachment storage supporting Amazon S3 (presigned URLs) and local private dir."""

    def __init__(self) -> None:
        self.backend = settings.STORAGE_BACKEND.lower()
        self.local_root = Path(settings.LOCAL_UPLOAD_DIR).resolve()
        if self.backend == "local":
            self.local_root.mkdir(parents=True, exist_ok=True)

    def _get_s3_client(self):
        import boto3

        kwargs: dict = {"region_name": settings.AWS_REGION}
        if settings.AWS_ACCESS_KEY_ID and settings.AWS_SECRET_ACCESS_KEY:
            kwargs["aws_access_key_id"] = settings.AWS_ACCESS_KEY_ID
            kwargs["aws_secret_access_key"] = settings.AWS_SECRET_ACCESS_KEY
        return boto3.client("s3", **kwargs)

    def generate_storage_key(self, complaint_id: uuid.UUID, extension: str) -> str:
        # Pure UUID key — NEVER includes student name, PRN, email, or original filename.
        return f"complaints/{complaint_id}/{uuid.uuid4().hex}{extension}"

    def save_bytes(self, storage_key: str, data: bytes, content_type: str) -> str:
        if self.backend == "s3":
            if not settings.AWS_S3_BUCKET:
                raise RuntimeError("AWS_S3_BUCKET is not configured for S3 storage backend.")
            client = self._get_s3_client()
            client.put_object(
                Bucket=settings.AWS_S3_BUCKET,
                Key=storage_key,
                Body=data,
                ContentType=content_type,
                ServerSideEncryption="AES256",
            )
            return "s3"

        target = (self.local_root / storage_key).resolve()
        if not str(target).startswith(str(self.local_root)):
            raise ValueError("Invalid storage key path traversal detected.")
        target.parent.mkdir(parents=True, exist_ok=True)
        target.write_bytes(data)
        return "local"

    def read_bytes(self, storage_key: str, backend_name: Optional[str] = None) -> bytes:
        use_backend = (backend_name or self.backend).lower()
        if use_backend == "s3":
            client = self._get_s3_client()
            resp = client.get_object(Bucket=settings.AWS_S3_BUCKET, Key=storage_key)
            return resp["Body"].read()

        target = (self.local_root / storage_key).resolve()
        if not str(target).startswith(str(self.local_root)):
            raise ValueError("Invalid storage key path traversal detected.")
        return target.read_bytes()

    def generate_s3_presigned_url(self, storage_key: str, safe_download_name: str, content_type: str) -> str:
        client = self._get_s3_client()
        return client.generate_presigned_url(
            "get_object",
            Params={
                "Bucket": settings.AWS_S3_BUCKET,
                "Key": storage_key,
                "ResponseContentType": content_type,
                "ResponseContentDisposition": f'inline; filename="{safe_download_name}"',
            },
            ExpiresIn=settings.S3_PRESIGNED_URL_EXPIRE_SECONDS,
        )

    def read_as_data_url_if_image(self, storage_key: str, content_type: str, backend_name: str) -> Optional[str]:
        if not content_type.startswith("image/"):
            return None
        try:
            raw = self.read_bytes(storage_key, backend_name)
            if len(raw) > 2 * 1024 * 1024:
                return None  # Cap vision payload size to control token cost
            encoded = base64.b64encode(raw).decode("ascii")
            return f"data:{content_type};base64,{encoded}"
        except Exception:
            return None


storage_service = StorageService()
