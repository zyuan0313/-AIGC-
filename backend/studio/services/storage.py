import mimetypes
import uuid
from pathlib import Path

from django.conf import settings
from django.core.files.storage import default_storage

from studio.models import MediaAsset


def _kind(content_type, filename):
    value = (content_type or mimetypes.guess_type(filename)[0] or "").lower()
    if value == "application/octet-stream":
        value = (mimetypes.guess_type(filename)[0] or value).lower()
    if value.startswith("image/"):
        return MediaAsset.Kind.IMAGE
    if value.startswith("video/"):
        return MediaAsset.Kind.VIDEO
    if value.startswith("audio/"):
        return MediaAsset.Kind.AUDIO
    return MediaAsset.Kind.OTHER


def tos_configured():
    return bool(settings.TOS_ENDPOINT and settings.TOS_BUCKET and settings.TOS_ACCESS_KEY and settings.TOS_SECRET_KEY)


def tos_client():
    if not tos_configured():
        return None
    import tos
    return tos.TosClientV2(settings.TOS_ACCESS_KEY, settings.TOS_SECRET_KEY, settings.TOS_ENDPOINT, settings.TOS_REGION)


def media_access_url(storage_key, *, expires_in=3600):
    if settings.TOS_PUBLIC_BASE_URL:
        return f"{settings.TOS_PUBLIC_BASE_URL}/{storage_key}"
    client = tos_client()
    if client:
        return client.generate_presigned_url("GET", settings.TOS_BUCKET, storage_key, ExpiresIn=expires_in)
    return ""


def save_uploaded_file(uploaded):
    safe_name = Path(uploaded.name).name.replace("\\", "_").replace("/", "_")[:180]
    key = f"uploads/{uuid.uuid4().hex}_{safe_name}"
    client = tos_client()
    if client:
        uploaded.file.seek(0)
        client.put_object(
            settings.TOS_BUCKET, key, content_length=uploaded.size,
            content_type=uploaded.content_type or "application/octet-stream", content=uploaded.file,
        )
        saved_key, backend, public_url, metadata = key, "tos", "", {}
    else:
        saved_key = default_storage.save(key, uploaded)
        backend, public_url, metadata = "local", f"{settings.MEDIA_URL}{saved_key}", {}
    return MediaAsset.objects.create(
        original_name=uploaded.name[:255],
        kind=_kind(uploaded.content_type, uploaded.name),
        content_type=uploaded.content_type or "application/octet-stream",
        size_bytes=uploaded.size,
        storage_backend=backend,
        storage_key=saved_key,
        public_url=public_url,
        metadata=metadata,
    )


def provider_url(asset):
    """Only URLs usable by the remote provider can be sent upstream."""
    if asset.storage_backend == "tos":
        return media_access_url(asset.storage_key)
    return ""


def persist_generated_media(data, filename, content_type):
    from django.core.files.base import ContentFile
    from io import BytesIO
    import base64

    key = f"outputs/{uuid.uuid4().hex}_{Path(filename).name}"
    if isinstance(data, str) and data.startswith("data:"):
        data = data.split(",", 1)[1]
    if isinstance(data, str):
        raw = base64.b64decode(data)
    else:
        raw = data
    client = tos_client()
    if client:
        client.put_object(settings.TOS_BUCKET, key, content_length=len(raw), content_type=content_type, content=BytesIO(raw))
        saved_key, backend, public_url, metadata = key, "tos", "", {}
    else:
        saved_key = default_storage.save(key, ContentFile(raw))
        backend, public_url, metadata = "local", f"{settings.MEDIA_URL}{saved_key}", {}
    media_asset = MediaAsset.objects.create(
        original_name=Path(filename).name, kind=_kind(content_type, filename), content_type=content_type,
        size_bytes=len(raw), storage_backend=backend, storage_key=saved_key, public_url=public_url, metadata=metadata,
    )
    return media_asset


def persist_generated_stream(stream, filename, content_type, content_length):
    """Stream an Ark result into the private TOS bucket without a local or MySQL copy."""
    client = tos_client()
    if client is None:
        raise RuntimeError("TOS 凭据未配置，不能把远端生成结果流式转存到 TOS。")
    key = f"outputs/{uuid.uuid4().hex}_{Path(filename).name}"
    client.put_object(
        settings.TOS_BUCKET, key, content_length=content_length,
        content_type=content_type or "application/octet-stream", content=stream,
    )
    return MediaAsset.objects.create(
        original_name=Path(filename).name, kind=_kind(content_type, filename), content_type=content_type or "application/octet-stream",
        size_bytes=content_length or 0, storage_backend="tos", storage_key=key, public_url="", metadata={},
    )
