import json
import hashlib
import logging
import time
import uuid
from datetime import datetime

import requests
from django.conf import settings
from django.utils import timezone

from studio.models import ApiCallLog

logger = logging.getLogger(__name__)


class IntegrationError(Exception):
    def __init__(self, message, *, request_id="", status_code=None, response_text=""):
        super().__init__(message)
        self.request_id = request_id
        self.status_code = status_code
        self.response_text = response_text


def _safe_log_body(value):
    """Keep prompt/parameters and a stable digest for binary references without bloating MySQL rows."""
    if isinstance(value, dict):
        return {key: _safe_log_body(item) for key, item in value.items()}
    if isinstance(value, list):
        return [_safe_log_body(item) for item in value]
    if isinstance(value, str) and value.startswith("data:") and ";base64," in value:
        header, encoded = value.split(",", 1)
        return {
            "inline_media": True,
            "content_type": header[5:].split(";", 1)[0],
            "encoded_bytes": len(encoded),
            "sha256_base64_payload": hashlib.sha256(encoded.encode("ascii", errors="ignore")).hexdigest(),
        }
    return value


def _request_id(headers, payload):
    lowered = {str(k).lower(): v for k, v in (headers or {}).items()}
    body = payload if isinstance(payload, dict) else {}
    error = body.get("error") if isinstance(body.get("error"), dict) else {}
    return str(lowered.get("x-tt-logid") or lowered.get("x-request-id") or lowered.get("request-id")
               or body.get("request_id") or body.get("requestId") or error.get("request_id") or "")


def ark_request(method, path, body=None, *, parent_task_id=None, log_body=None, timeout=180):
    if not settings.ARK_API_KEY:
        raise IntegrationError("还没有配置方舟 API Key。请在项目根目录 .env 中填写 ARK_API_KEY，再重启后端。")
    url = f"{settings.ARK_BASE_URL}{path}"
    started = timezone.now()
    tick = time.perf_counter()
    response = None
    parsed = {}
    error_message = ""
    request_id = ""
    try:
        response = requests.request(
            method, url,
            json=body if method.upper() not in {"GET", "HEAD"} else None,
            headers={"Authorization": f"Bearer {settings.ARK_API_KEY}", "Content-Type": "application/json", "X-Client-Request-Id": str(parent_task_id or uuid.uuid4())},
            timeout=timeout,
        )
        raw_text = response.text or ""
        try:
            parsed = response.json()
        except ValueError:
            parsed = {}
        request_id = _request_id(response.headers, parsed)
        if not response.ok:
            message = (parsed.get("error", {}).get("message") if isinstance(parsed.get("error"), dict) else None) or f"方舟请求失败（HTTP {response.status_code}）"
            error_message = str(message)
            raise IntegrationError(error_message, request_id=request_id, status_code=response.status_code, response_text=raw_text)
        return parsed, response
    except requests.RequestException as exc:
        error_message = f"连接方舟失败：{exc}"
        raise IntegrationError(error_message, request_id=request_id) from exc
    finally:
        ended = timezone.now()
        elapsed = max(0, int((time.perf_counter() - tick) * 1000))
        headers = dict(response.headers) if response is not None else {}
        raw_text = response.text if response is not None else ""
        status_code = response.status_code if response is not None else None
        request_id = request_id or _request_id(headers, parsed)
        try:
            ApiCallLog.objects.create(
                parent_task_id=parent_task_id,
                upstream_request_id=request_id,
                endpoint=path,
                method=method.upper(),
                request_body=_safe_log_body(log_body if log_body is not None else (body or {})),
                response_status=status_code,
                response_headers=headers,
                response_text=raw_text,
                error_message=error_message,
                started_at=started,
                finished_at=ended,
                elapsed_ms=elapsed,
            )
        except Exception:
            logger.exception("Could not persist Ark call log; parent_task_id=%s request_id=%s", parent_task_id, request_id)


def extract_response_text(payload):
    pieces = []
    for item in payload.get("output", []) if isinstance(payload, dict) else []:
        for content in item.get("content", []) if isinstance(item, dict) else []:
            if content.get("type") in {"output_text", "text"} and content.get("text"):
                pieces.append(content["text"])
    if pieces:
        return "\n".join(pieces).strip()
    return str(payload.get("output_text") or "").strip() if isinstance(payload, dict) else ""


def responses_text(prompt, *, system_prompt="", parent_task_id=None, images=None, media_items=None, media_log=None, previous_response_id=None):
    content = [{"type": "input_text", "text": prompt}]
    for image_url in images or []:
        content.append({"type": "input_image", "image_url": image_url, "detail": "high"})
    for item in media_items or []:
        content.append(item)
    user_message = {"role": "user", "content": content}
    body = {
        "model": settings.ARK_RESPONSES_MODEL,
        "input": ([{"role": "system", "content": system_prompt}] if system_prompt else []) + [user_message],
        "store": True,
        "prompt_cache_key": "seedance-studio-v1",
    }
    if previous_response_id:
        body["previous_response_id"] = previous_response_id
    logged_body = {**body, "reference_files": media_log or []}
    payload, response = ark_request("POST", "/responses", body, parent_task_id=parent_task_id, log_body=logged_body, timeout=240)
    return extract_response_text(payload), payload, response
