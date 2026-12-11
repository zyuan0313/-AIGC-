import base64
import logging
import mimetypes
import re
import tempfile
import time
from pathlib import Path

import requests
from django.conf import settings
from django.db import close_old_connections
from django.utils import timezone

from studio.models import GenerationJob, GenerationOutput, MediaAsset
from studio.services.ark import IntegrationError, ark_request
from studio.services.storage import persist_generated_media, persist_generated_stream, provider_url, tos_configured

logger = logging.getLogger(__name__)

_SIZES = {
    "1K": {"1:1": "1024x1024", "4:3": "1152x864", "3:4": "864x1152", "16:9": "1424x800", "9:16": "800x1424", "3:2": "1248x832", "2:3": "832x1248"},
    "1.5K": {"1:1": "1536x1536", "4:3": "1792x1344", "3:4": "1344x1792", "16:9": "2048x1152", "9:16": "1152x2048", "3:2": "1872x1248", "2:3": "1248x1872"},
    "2K": {"1:1": "2048x2048", "4:3": "2368x1776", "3:4": "1776x2368", "16:9": "2816x1584", "9:16": "1584x2816", "3:2": "2496x1664", "2:3": "1664x2496"},
}


def _local_data_url(asset):
    path = Path(settings.MEDIA_ROOT) / asset.storage_key
    content_type = asset.content_type or mimetypes.guess_type(asset.original_name)[0] or "application/octet-stream"
    if not path.exists():
        return ""
    if path.stat().st_size > 10 * 1024 * 1024:
        raise ValueError(f"参考图《{asset.original_name}》大于 10 MB，请压缩后重新上传。")
    encoded = base64.b64encode(path.read_bytes()).decode("ascii")
    return f"data:{content_type};base64,{encoded}"


def _image_input(asset):
    return provider_url(asset) or _local_data_url(asset)


def _save_remote_media(url, name, content_type, job):
    started = timezone.now()
    tick = time.perf_counter()
    response = None
    error = ""
    try:
        response = requests.get(url, headers={"Accept-Encoding": "identity"}, timeout=180, stream=True)
        response.raise_for_status()
        result_type = content_type or response.headers.get("Content-Type", "application/octet-stream")
        if tos_configured():
            # Bounded spool keeps memory predictable and gives the SDK a known, rewindable stream.
            with tempfile.SpooledTemporaryFile(max_size=8 * 1024 * 1024) as spool:
                total = 0
                for chunk in response.iter_content(chunk_size=1024 * 1024):
                    if chunk:
                        spool.write(chunk)
                        total += len(chunk)
                spool.seek(0)
                asset = persist_generated_stream(spool, name, result_type, total)
        else:
            asset = persist_generated_media(response.content, name, result_type)
        return asset
    except Exception as exc:
        error = str(exc)
        raise
    finally:
        ended = timezone.now()
        try:
            from studio.models import ApiCallLog
            ApiCallLog.objects.create(
                parent_task_id=job.id,
                upstream_request_id=job.upstream_request_id,
                endpoint="provider-output-download",
                method="GET",
                request_body={"url": url, "output_name": name},
                response_status=response.status_code if response is not None else None,
                response_headers=dict(response.headers) if response is not None else {},
                response_text="[binary response body omitted; downloaded bytes stored as media asset]" if response is not None else "",
                error_message=error,
                started_at=started,
                finished_at=ended,
                elapsed_ms=max(0, int((time.perf_counter() - tick) * 1000)),
            )
        except Exception:
            logger.exception("Could not persist media download log; job_id=%s", job.id)


def _reference_assets(job):
    ids = job.request_body.get("reference_asset_ids", [])
    assets = {str(asset.id): asset for asset in MediaAsset.objects.filter(id__in=ids)}
    return [assets[key] for key in ids if key in assets]


def _make_image(job):
    params = job.parameters or {}
    ratio = params.get("aspect_ratio", "1:1")
    resolution = params.get("resolution", "1K")
    size = _SIZES.get(resolution, _SIZES["1K"]).get(ratio, _SIZES["1K"]["1:1"])
    prompt = job.model_prompt
    style = params.get("style_strength")
    if style is not None:
        prompt += f"\n风格参考跟随程度：{style}/100。"
    refs = _reference_assets(job)
    local_refs = [asset for asset in refs if asset.kind == MediaAsset.Kind.IMAGE and asset.storage_backend != "tos"]
    if sum(asset.size_bytes for asset in local_refs) > 40 * 1024 * 1024:
        raise ValueError("本机参考图总计超过 40 MB。请配置 TOS，或减少/压缩参考图后重试。")
    image_inputs = [_image_input(asset) for asset in refs if asset.kind == MediaAsset.Kind.IMAGE]
    if len(image_inputs) > 14:
        raise ValueError("Seedream 参考图最多 14 张，请减少后再生成。")
    body = {
        "model": settings.ARK_IMAGE_MODEL,
        "prompt": prompt,
        "size": size,
        "n": max(1, min(4, int(params.get("count", 1)))),
        "response_format": "url",
        "watermark": False,
    }
    if image_inputs:
        body["image"] = image_inputs[0] if len(image_inputs) == 1 else image_inputs
    log_body = {**body, "reference_files": [{"id": str(asset.id), "name": asset.original_name, "storage_key": asset.storage_key, "order": index + 1} for index, asset in enumerate(refs)]}
    payload, response = ark_request("POST", "/images/generations", body, parent_task_id=job.id, log_body=log_body, timeout=300)
    data = payload.get("data") or payload.get("images") or []
    job.provider_model = settings.ARK_IMAGE_MODEL
    job.upstream_request_id = response.headers.get("x-tt-logid", "") or response.headers.get("x-request-id", "") or str(payload.get("request_id", ""))
    job.response_id = str(payload.get("id", ""))
    job.response_headers = dict(response.headers)
    job.response_text = response.text
    job.save(update_fields=["provider_model", "upstream_request_id", "response_id", "response_headers", "response_text", "updated_at"])
    if not data:
        raise IntegrationError("方舟已响应，但没有返回图片地址。请检查模型权限和 API 响应记录。", request_id=job.upstream_request_id, response_text=response.text)
    for index, item in enumerate(data, 1):
        url = item.get("url") or item.get("image_url")
        b64 = item.get("b64_json") or item.get("b64")
        asset = None
        media_url = url or ""
        if b64:
            asset = persist_generated_media(b64, f"{job.id}-{index}.png", "image/png")
            media_url = asset.public_url
        elif url:
            asset = _save_remote_media(url, f"{job.id}-{index}.png", "image/png", job)
            media_url = asset.public_url
        GenerationOutput.objects.create(
            job=job, asset=asset, index=index, media_url=media_url, media_type="image",
            display_prompt=job.display_prompt, model_prompt=job.model_prompt,
            parameters=job.parameters, upstream_request_id=job.upstream_request_id,
        )
    return payload


def _video_content(job):
    assets = _reference_assets(job)
    prompt = job.model_prompt.strip()
    content = [{"type": "text", "text": prompt}]
    for index, asset in enumerate(assets, 1):
        if asset.kind not in {MediaAsset.Kind.IMAGE, MediaAsset.Kind.VIDEO, MediaAsset.Kind.AUDIO}:
            raise ValueError(f"Seedance 参考素材仅支持图片、视频或音频：《{asset.original_name}》。")
        if not asset.ark_asset_id or asset.ark_asset_status != "active":
            raise ValueError(f"参考素材《{asset.original_name}》尚未通过方舟预处理，请等待状态变为 Active。")
        url = f"asset://{asset.ark_asset_id}"
        if asset.kind == MediaAsset.Kind.IMAGE:
            content.append({"type": "image_url", "image_url": {"url": url}})
        elif asset.kind == MediaAsset.Kind.VIDEO:
            content.append({"type": "video_url", "video_url": {"url": url}})
        elif asset.kind == MediaAsset.Kind.AUDIO:
            content.append({"type": "audio_url", "audio_url": {"url": url}})
    return content


def _find_video_url(value):
    if isinstance(value, dict):
        for key, item in value.items():
            if key == "video_url" and isinstance(item, str) and item.startswith("http"):
                return item
            if key == "url" and isinstance(item, str) and item.startswith("http") and any(ext in item.lower() for ext in (".mp4", ".webm", "video")):
                return item
            found = _find_video_url(item)
            if found:
                return found
    elif isinstance(value, list):
        for item in value:
            found = _find_video_url(item)
            if found:
                return found
    return ""


def _make_video(job):
    params = job.parameters or {}
    is_draft = job.video_mode == "sample"
    model = settings.ARK_VIDEO_DRAFT_MODEL if is_draft else settings.ARK_VIDEO_MODEL
    body = {
        "model": model,
        "content": _video_content(job),
        "duration": max(4, min(15, int(params.get("duration", 5)))),
        "ratio": params.get("aspect_ratio", "16:9"),
        "resolution": "480p" if is_draft else params.get("resolution", "720p"),
        "watermark": bool(params.get("watermark", False)),
    }
    if is_draft:
        body["draft"] = True
    log_body = {**body, "reference_files": [{"id": str(asset.id), "name": asset.original_name, "storage_key": asset.storage_key, "order": index + 1} for index, asset in enumerate(_reference_assets(job))]}
    payload, response = ark_request("POST", "/contents/generations/tasks", body, parent_task_id=job.id, log_body=log_body, timeout=180)
    task_id = str(payload.get("id") or payload.get("task_id") or "")
    job.provider_model = model
    job.upstream_request_id = response.headers.get("x-tt-logid", "") or response.headers.get("x-request-id", "") or str(payload.get("request_id", ""))
    job.provider_task_id = task_id
    job.response_headers = dict(response.headers)
    job.response_text = response.text
    job.save(update_fields=["provider_model", "upstream_request_id", "provider_task_id", "response_headers", "response_text", "updated_at"])
    if not task_id:
        raise IntegrationError("Seedance 没有返回任务编号。请查看请求日志。", request_id=job.upstream_request_id, response_text=response.text)
    deadline = time.monotonic() + 900
    last_payload = payload
    while time.monotonic() < deadline:
        status_payload, status_response = ark_request("GET", f"/contents/generations/tasks/{task_id}", parent_task_id=job.id, timeout=90)
        last_payload = status_payload
        job.response_headers = dict(status_response.headers)
        job.response_text = status_response.text
        status = str(status_payload.get("status") or "").lower()
        if status in {"succeeded", "success", "completed", "completed_successfully"}:
            url = _find_video_url(status_payload)
            if not url:
                raise IntegrationError("视频任务显示完成，但没有找到视频地址。请查看请求日志。", request_id=job.upstream_request_id, response_text=status_response.text)
            asset = _save_remote_media(url, f"{job.id}.mp4", "video/mp4", job)
            GenerationOutput.objects.create(
                job=job, asset=asset, index=1, media_url=asset.public_url, media_type="video",
                display_prompt=job.display_prompt, model_prompt=job.model_prompt,
                parameters=job.parameters, upstream_request_id=job.upstream_request_id, provider_task_id=task_id,
            )
            break
        if status in {"failed", "failure", "cancelled", "canceled"}:
            raise IntegrationError(str(status_payload.get("error") or "视频生成失败，请调整提示词或参考素材后重试。"), request_id=job.upstream_request_id, response_text=status_response.text)
        time.sleep(5)
    else:
        raise IntegrationError("视频生成超过 15 分钟仍未结束。任务编号已保存，可稍后在记录里查看。", request_id=job.upstream_request_id)
    job.response_id = str(last_payload.get("id", ""))
    return last_payload


def execute_generation_job(job_id):
    close_old_connections()
    try:
        job = GenerationJob.objects.get(id=job_id)
        job.status = GenerationJob.Status.RUNNING
        job.started_at = timezone.now()
        job.save(update_fields=["status", "started_at", "updated_at"])
        if job.kind == GenerationJob.Kind.IMAGE:
            result = _make_image(job)
        elif job.kind == GenerationJob.Kind.VIDEO:
            result = _make_video(job)
        else:
            raise ValueError("This job kind is not an asynchronous generation task.")
        job.status = GenerationJob.Status.SUCCEEDED
        job.result_data = {"type": "generation", "output_count": job.outputs.count()}
        job.finished_at = timezone.now()
        job.elapsed_ms = max(0, int((job.finished_at - job.started_at).total_seconds() * 1000))
        job.save(update_fields=["status", "result_data", "finished_at", "elapsed_ms", "response_id", "response_headers", "response_text", "updated_at"])
    except Exception as exc:
        logger.exception("Generation job failed; job_id=%s", job_id)
        try:
            job = GenerationJob.objects.get(id=job_id)
            job.status = GenerationJob.Status.FAILED
            job.error_message = str(exc)
            job.finished_at = timezone.now()
            if job.started_at:
                job.elapsed_ms = max(0, int((job.finished_at - job.started_at).total_seconds() * 1000))
            if isinstance(exc, IntegrationError) and exc.request_id and not job.upstream_request_id:
                job.upstream_request_id = exc.request_id
            if isinstance(exc, IntegrationError) and exc.response_text and not job.response_text:
                job.response_text = exc.response_text
            job.save(update_fields=["status", "error_message", "finished_at", "elapsed_ms", "upstream_request_id", "response_text", "updated_at"])
        except Exception:
            logger.exception("Could not record generation failure; job_id=%s", job_id)
    finally:
        close_old_connections()
