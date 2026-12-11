import hashlib
import hmac
import json
import logging
import time
from datetime import datetime, timedelta, timezone as datetime_timezone
from urllib.parse import urlencode, urlparse
from uuid import UUID

import requests
from django.conf import settings
from django.db import IntegrityError, transaction
from django.utils import timezone

from studio.models import ApiCallLog, ArkAssetLibraryConfig, MediaAsset, GenerationAssetUsage

logger = logging.getLogger(__name__)
_API_VERSION = "2024-01-01"
_CREATE_LIMIT = 3
_CREATE_WINDOW_SECONDS = 60


class ArkAssetLibraryError(RuntimeError):
    pass


def configured():
    return bool(settings.ARK_ACCESS_KEY and settings.ARK_SECRET_KEY and settings.ARK_ASSET_PROJECT_NAME)


def _singleton_config():
    try:
        ArkAssetLibraryConfig.objects.get_or_create(
            id=1, defaults={"project_name": settings.ARK_ASSET_PROJECT_NAME}
        )
    except IntegrityError:
        pass
    return ArkAssetLibraryConfig.objects.get(id=1)


def _signed_request(action, body, *, parent_task_id=None, log_body=None):
    if not configured():
        raise ArkAssetLibraryError("方舟素材资产库尚未配置。请在项目根目录 .env 填写 ARK_ACCESS_KEY 和 ARK_SECRET_KEY。")

    query = urlencode(sorted({"Action": action, "Version": _API_VERSION}.items()))
    url = f"{settings.ARK_OPENAPI_BASE_URL}/?{query}"
    host = urlparse(settings.ARK_OPENAPI_BASE_URL).netloc
    payload = json.dumps(body, ensure_ascii=False, separators=(",", ":")).encode("utf-8")
    payload_hash = hashlib.sha256(payload).hexdigest()
    x_date = timezone.now().astimezone(datetime_timezone.utc).strftime("%Y%m%dT%H%M%SZ")
    short_date = x_date[:8]

    canonical_headers = "\n".join((
        "content-type:application/json",
        f"host:{host}",
        f"x-content-sha256:{payload_hash}",
        f"x-date:{x_date}",
    ))
    signed_headers = "content-type;host;x-content-sha256;x-date"
    canonical_request = "\n".join(("POST", "/", query, canonical_headers, signed_headers, payload_hash))
    credential_scope = f"{short_date}/cn-beijing/ark/request"
    string_to_sign = "\n".join((
        "HMAC-SHA256",
        x_date,
        credential_scope,
        hashlib.sha256(canonical_request.encode("utf-8")).hexdigest(),
    ))

    def sign(key, value):
        return hmac.new(key, value.encode("utf-8"), hashlib.sha256).digest()

    key_date = sign(settings.ARK_SECRET_KEY.encode("utf-8"), short_date)
    key_region = sign(key_date, "cn-beijing")
    key_service = sign(key_region, "ark")
    signing_key = sign(key_service, "request")
    signature = hmac.new(signing_key, string_to_sign.encode("utf-8"), hashlib.sha256).hexdigest()
    headers = {
        "Content-Type": "application/json",
        "X-Date": x_date,
        "X-Content-Sha256": payload_hash,
        "Authorization": (
            f"HMAC-SHA256 Credential={settings.ARK_ACCESS_KEY}/{credential_scope}, "
            f"SignedHeaders={signed_headers}, Signature={signature}"
        ),
    }

    started = timezone.now()
    tick = time.perf_counter()
    response = None
    error = ""
    payload_json = {}
    try:
        response = requests.post(url, data=payload, headers=headers, timeout=60)
        try:
            payload_json = response.json()
        except ValueError:
            payload_json = {}
        if not response.ok:
            metadata = payload_json.get("ResponseMetadata", {}) if isinstance(payload_json, dict) else {}
            api_error = metadata.get("Error", {}) if isinstance(metadata, dict) else {}
            error = str(api_error.get("Message") or f"方舟素材库请求失败（HTTP {response.status_code}）")
            raise ArkAssetLibraryError(error)
        metadata = payload_json.get("ResponseMetadata", {}) if isinstance(payload_json, dict) else {}
        api_error = metadata.get("Error", {}) if isinstance(metadata, dict) else {}
        if api_error:
            error = str(api_error.get("Message") or api_error.get("Code") or "方舟素材库请求失败。")
            raise ArkAssetLibraryError(error)
        return payload_json.get("Result") or {}, response
    except requests.RequestException as exc:
        error = f"连接方舟素材库失败：{exc}"
        raise ArkAssetLibraryError(error) from exc
    finally:
        ended = timezone.now()
        result_headers = dict(response.headers) if response is not None else {}
        result_text = response.text if response is not None else ""
        response_meta = payload_json.get("ResponseMetadata", {}) if isinstance(payload_json, dict) else {}
        try:
            ApiCallLog.objects.create(
                parent_task_id=parent_task_id if isinstance(parent_task_id, UUID) else None,
                upstream_request_id=(
                    (response.headers.get("x-tt-logid") or response.headers.get("x-request-id") or "")
                    if response is not None else ""
                ) or (str(response_meta.get("RequestId", "")) if isinstance(response_meta, dict) else ""),
                endpoint=f"{settings.ARK_OPENAPI_BASE_URL}/?Action={action}&Version={_API_VERSION}",
                method="POST",
                request_body=log_body if log_body is not None else body,
                response_status=response.status_code if response is not None else None,
                response_headers=result_headers,
                response_text=result_text,
                error_message=error,
                started_at=started,
                finished_at=ended,
                elapsed_ms=max(0, int((time.perf_counter() - tick) * 1000)),
            )
        except Exception:
            logger.exception("Could not persist Ark asset API log; action=%s", action)


def _get_or_create_group():
    config = _singleton_config()
    with transaction.atomic():
        config = ArkAssetLibraryConfig.objects.select_for_update().get(id=config.id)
        if config.project_name != settings.ARK_ASSET_PROJECT_NAME and config.group_id:
            raise ArkAssetLibraryError(
                "素材组属于另一个 Ark ProjectName。请恢复原项目配置，或先在方舟控制台处理旧素材组后再切换项目。"
            )
        if config.project_name != settings.ARK_ASSET_PROJECT_NAME:
            config.project_name = settings.ARK_ASSET_PROJECT_NAME
            config.group_id = ""
            config.save(update_fields=["project_name", "group_id", "updated_at"])
        if not config.group_id:
            result, _ = _signed_request(
                "CreateAssetGroup",
                {
                    "Name": "灵感工坊参考素材",
                    "Description": "灵感工坊用户上传并经方舟预处理的图片、视频和音频参考素材",
                    "GroupType": "AIGC",
                    "ProjectName": settings.ARK_ASSET_PROJECT_NAME,
                },
            )
            group_id = str(result.get("Id", ""))
            if not group_id:
                raise ArkAssetLibraryError("方舟没有返回素材组 ID。请检查接口日志和 IAM 权限。")
            config.group_id = group_id
            config.save(update_fields=["group_id", "updated_at"])
        return config.group_id


def _reserve_create_slot():
    """Enforce a process-independent rolling cap of three CreateAsset calls per minute."""
    while True:
        config = _singleton_config()
        wait_seconds = 0.0
        with transaction.atomic():
            config = ArkAssetLibraryConfig.objects.select_for_update().get(id=config.id)
            now = timezone.now()
            cutoff = now - timedelta(seconds=_CREATE_WINDOW_SECONDS)
            timestamps = []
            for value in config.create_call_times or []:
                try:
                    parsed = datetime.fromisoformat(value)
                    if timezone.is_naive(parsed):
                        parsed = timezone.make_aware(parsed, timezone.get_current_timezone())
                    if parsed > cutoff:
                        timestamps.append(parsed)
                except (TypeError, ValueError):
                    continue
            timestamps.sort()
            if len(timestamps) < _CREATE_LIMIT:
                timestamps.append(now)
                config.create_call_times = [item.isoformat() for item in timestamps]
                config.save(update_fields=["create_call_times", "updated_at"])
                return
            wait_seconds = max(0.2, (timestamps[0] + timedelta(seconds=_CREATE_WINDOW_SECONDS) - now).total_seconds() + 0.1)
            config.create_call_times = [item.isoformat() for item in timestamps]
            config.save(update_fields=["create_call_times", "updated_at"])
        time.sleep(wait_seconds)


def _validate_asset_for_library(asset):
    if asset.storage_backend != "tos":
        raise ArkAssetLibraryError("请先配置 TOS 并重新上传素材，方舟需要可访问的素材 URL。")
    if asset.kind not in {MediaAsset.Kind.IMAGE, MediaAsset.Kind.VIDEO, MediaAsset.Kind.AUDIO}:
        raise ArkAssetLibraryError("方舟素材资产只支持图片、视频或音频文件。")
    suffix = asset.original_name.rsplit(".", 1)[-1].lower() if "." in asset.original_name else ""
    limits = {
        MediaAsset.Kind.IMAGE: ({"jpg", "jpeg", "png", "webp", "tif", "tiff", "gif", "heic", "heif"}, 30 * 1024 * 1024),
        MediaAsset.Kind.VIDEO: ({"mp4", "mov"}, 200 * 1024 * 1024),
        MediaAsset.Kind.AUDIO: ({"wav", "mp3"}, 15 * 1024 * 1024),
    }
    allowed, max_size = limits[asset.kind]
    if suffix not in allowed:
        raise ArkAssetLibraryError(f"方舟素材库暂不支持该格式：{asset.original_name}。")
    if asset.size_bytes >= max_size and asset.kind == MediaAsset.Kind.IMAGE:
        raise ArkAssetLibraryError("方舟图片素材需小于 30 MB。")
    if asset.size_bytes > max_size:
        raise ArkAssetLibraryError(f"素材超过方舟素材资产的 {max_size // (1024 * 1024)} MB 限制。")


def _delete_tos_source(asset):
    if asset.storage_backend == "tos" and asset.storage_key:
        from studio.services.storage import tos_client

        client = tos_client()
        if not client:
            raise ArkAssetLibraryError("TOS 凭据未配置，无法删除该素材文件。")
        client.delete_object(settings.TOS_BUCKET, asset.storage_key)
    elif asset.storage_backend == "local" and asset.storage_key:
        from pathlib import Path

        path = Path(settings.MEDIA_ROOT) / asset.storage_key
        if path.exists():
            path.unlink()


def delete_provider_asset(asset_id, *, parent_task_id=None):
    _signed_request(
        "DeleteAsset",
        {"Id": asset_id, "ProjectName": settings.ARK_ASSET_PROJECT_NAME},
        parent_task_id=parent_task_id,
    )


def delete_media_asset(asset, *, hard_delete=True):
    """Delete Ark's asset first, then its TOS/local source and DB record."""
    if asset.ark_asset_id:
        delete_provider_asset(asset.ark_asset_id, parent_task_id=asset.id)
        asset.ark_asset_id = ""
        asset.ark_asset_status = "deleted"
        asset.ark_asset_error = ""
        asset.ark_asset_delete_requested = False
        asset.save(update_fields=["ark_asset_id", "ark_asset_status", "ark_asset_error", "ark_asset_delete_requested"])
    _delete_tos_source(asset)
    if hard_delete:
        asset.delete()
    else:
        asset.ark_asset_status = "deleted"
        asset.ark_asset_error = ""
        asset.ark_asset_delete_requested = False
        asset.save(update_fields=["ark_asset_id", "ark_asset_status", "ark_asset_error", "ark_asset_delete_requested"])


def create_ark_asset(asset_id):
    """Upload a user-provided image/video/audio file and persist its Ark Asset ID."""
    asset = MediaAsset.objects.filter(id=asset_id).first()
    if not asset:
        return
    try:
        if asset.ark_asset_delete_requested:
            delete_media_asset(asset)
            return
        _validate_asset_for_library(asset)
        group_id = _get_or_create_group()
        _reserve_create_slot()
        asset = MediaAsset.objects.filter(id=asset_id).first()
        if not asset:
            return
        if asset.ark_asset_delete_requested:
            delete_media_asset(asset)
            return
        from studio.services.storage import media_access_url

        source_url = media_access_url(asset.storage_key, expires_in=3600)
        if not source_url:
            raise ArkAssetLibraryError("TOS 没有生成可供方舟读取的临时 URL。")
        result, _ = _signed_request(
            "CreateAsset",
            {
                "GroupId": group_id,
                "URL": source_url,
                "Name": asset.original_name[:64],
                "AssetType": {
                    MediaAsset.Kind.IMAGE: "Image",
                    MediaAsset.Kind.VIDEO: "Video",
                    MediaAsset.Kind.AUDIO: "Audio",
                }[asset.kind],
                "ProjectName": settings.ARK_ASSET_PROJECT_NAME,
            },
            parent_task_id=asset.id,
            log_body={
                "GroupId": group_id,
                "URL": "<private TOS presigned URL redacted>",
                "storage_key": asset.storage_key,
                "Name": asset.original_name[:64],
                "AssetType": asset.kind,
                "ProjectName": settings.ARK_ASSET_PROJECT_NAME,
            },
        )
        provider_id = str(result.get("Id", ""))
        if not provider_id:
            raise ArkAssetLibraryError("方舟没有返回素材 Asset ID。")
        current = MediaAsset.objects.filter(id=asset_id).first()
        if not current:
            delete_provider_asset(provider_id, parent_task_id=asset_id)
            return
        asset = current
        if asset.ark_asset_delete_requested:
            delete_provider_asset(provider_id, parent_task_id=asset.id)
            asset.ark_asset_id = ""
            asset.ark_asset_status = "deleted"
            asset.ark_asset_error = ""
            asset.save(update_fields=["ark_asset_id", "ark_asset_status", "ark_asset_error"])
            delete_media_asset(asset)
            return
        asset.uses_ark_asset_library = True
        asset.ark_asset_id = provider_id
        asset.ark_asset_group_id = group_id
        asset.ark_asset_status = "processing"
        asset.ark_asset_error = ""
        asset.ark_asset_delete_requested = False
        asset.save(update_fields=["uses_ark_asset_library", "ark_asset_id", "ark_asset_group_id", "ark_asset_status", "ark_asset_error", "ark_asset_delete_requested"])
    except Exception as exc:
        logger.exception("Ark asset creation failed; asset_id=%s", asset_id)
        current = MediaAsset.objects.filter(id=asset_id).first()
        if current and current.ark_asset_delete_requested:
            try:
                delete_media_asset(current)
            except Exception:
                logger.exception("Could not finish deletion of a canceled Ark asset; asset_id=%s", asset_id)
        elif current:
            current.uses_ark_asset_library = True
            current.ark_asset_status = "failed"
            current.ark_asset_error = str(exc)[:4000]
            current.save(update_fields=["uses_ark_asset_library", "ark_asset_status", "ark_asset_error"])


def refresh_ark_asset(asset):
    if not asset.ark_asset_id or asset.ark_asset_status not in {"processing", "active", "failed"}:
        return asset
    result, _ = _signed_request(
        "GetAsset",
        {"Id": asset.ark_asset_id, "ProjectName": settings.ARK_ASSET_PROJECT_NAME},
        parent_task_id=asset.id,
    )
    status = str(result.get("Status", "")).lower()
    if status == "active":
        asset.ark_asset_status = "active"
        asset.ark_asset_error = ""
    elif status == "processing":
        asset.ark_asset_status = "processing"
    elif status == "failed":
        error = result.get("Error") or {}
        asset.ark_asset_status = "failed"
        asset.ark_asset_error = str(error.get("Message") or error.get("Code") or "方舟素材预处理失败。")[:4000]
    asset.save(update_fields=["ark_asset_status", "ark_asset_error"])
    return asset


def request_ark_asset_deletion(asset):
    """If CreateAsset is still in flight, mark it for deletion; its worker cleans up on return."""
    if asset.ark_asset_status in {"queued", "processing"} and not asset.ark_asset_id:
        asset.ark_asset_delete_requested = True
        asset.ark_asset_status = "deleting"
        asset.save(update_fields=["ark_asset_delete_requested", "ark_asset_status"])
        return False
    delete_media_asset(asset)
    return True


def release_job_ark_assets(job_id):
    """Delete temporary library assets once every job using each asset is reviewed."""
    now = timezone.now()
    with transaction.atomic():
        usages = list(GenerationAssetUsage.objects.select_for_update().filter(job_id=job_id, released_at__isnull=True).select_related("asset"))
        if not usages:
            return []
        asset_ids = [usage.asset_id for usage in usages if usage.asset_id]
        GenerationAssetUsage.objects.filter(id__in=[usage.id for usage in usages]).update(released_at=now)
    deleted = []
    for asset in MediaAsset.objects.filter(id__in=asset_ids, uses_ark_asset_library=True).distinct():
        if GenerationAssetUsage.objects.filter(asset=asset, released_at__isnull=True).exists():
            continue
        if not asset.ark_asset_id:
            continue
        try:
            delete_provider_asset(asset.ark_asset_id, parent_task_id=asset.id)
            asset.ark_asset_id = ""
            asset.ark_asset_status = "deleted"
            asset.ark_asset_error = ""
            asset.save(update_fields=["ark_asset_id", "ark_asset_status", "ark_asset_error"])
            deleted.append(str(asset.id))
        except Exception as exc:
            logger.exception("Could not delete reviewed Ark asset; asset_id=%s", asset.id)
            asset.ark_asset_status = "delete_failed"
            asset.ark_asset_error = str(exc)[:4000]
            asset.save(update_fields=["ark_asset_status", "ark_asset_error"])
    return deleted
