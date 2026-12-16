from __future__ import annotations

import base64
from pathlib import Path

import httpx
from nonebot.log import logger

from ..backends import needs_api_key
from ..env_config import EnvConfig
from ..models import ImageData, ImageResponse, Usage
from .cache import b64_to_path
from .config_loader import get_config
from .errors import PublicError, redact_secrets, sanitize_api_error, sanitize_error

__all__ = ["edit_image", "generate_image"]


def _client_kwargs(cfg: EnvConfig) -> dict:
    kw: dict = {"timeout": cfg.draw_timeout, "trust_env": False}
    if cfg.draw_proxy:
        kw["proxy"] = cfg.draw_proxy
    return kw


def _safe_headers(headers: dict) -> dict:
    return {k: ("***" if k.lower() == "authorization" else v) for k, v in headers.items()}


def _sanitize_for_log(obj):
    if isinstance(obj, dict):
        sanitized = {}
        for k, v in obj.items():
            if k == "b64_json":
                sanitized[k] = "<bytes>"
            elif k == "error":
                sanitized[k] = "<redacted>"  # 上游 error 体可能含敏感信息
            else:
                sanitized[k] = _sanitize_for_log(v)
        return sanitized
    if isinstance(obj, list):
        return [_sanitize_for_log(i) for i in obj]
    return obj


def _build_usage(resp: ImageResponse, default_model: str) -> dict:
    usage = resp.usage or Usage()
    return {
        "model": resp.model or default_model,
        "input_tokens": usage.input_tokens,
        "output_tokens": usage.output_tokens,
        "total_tokens": usage.total_tokens,
    }


def _json_payload(
    cfg: EnvConfig, prompt: str, *, model: str | None = None, size: str | None = None, n: int | None = None
) -> dict:
    payload: dict = {"model": model or cfg.model, "prompt": prompt}
    if size:
        payload["size"] = size
    if cfg.draw_backend == "openai":
        payload["n"] = n or cfg.draw_n or 1
        payload["quality"] = cfg.draw_quality or "standard"
    return payload


def _extract_all(resp: ImageResponse) -> list[ImageData]:
    if resp.error:
        raise PublicError(sanitize_api_error(resp.error))
    if not resp.data:
        raise PublicError("❌ 上游响应不含图片数据，请稍后重试或联系管理员")
    return resp.data


def _results_from(resp: ImageResponse) -> list[str | Path]:
    results: list[str | Path] = []
    for img in _extract_all(resp):
        if img.b64_json:
            results.append(b64_to_path(img.b64_json)[0])
        elif img.url:
            results.append(img.url)
    if not results:
        raise ValueError("API 未返回图片 URL 或 b64_json")
    return results


def _parse_image_response(response: httpx.Response, url: str) -> ImageResponse:
    try:
        response.raise_for_status()
    except httpx.TimeoutException as e:
        logger.warning(f"[绘图] 上游超时 url={url}: {type(e).__name__}: {e}")
        raise RuntimeError("⏰ 上游服务超时，请稍后重试") from e
    except httpx.HTTPStatusError as e:
        body = (e.response.text or "").strip()
        logger.warning(f"[绘图] 上游 HTTP {e.response.status_code} url={url} body={redact_secrets(body[:500])}")
        raise RuntimeError(sanitize_error(e.response.status_code, body)) from e
    except httpx.HTTPError as e:
        logger.warning(f"[绘图] 上游网络错误 url={url}: {type(e).__name__}: {e}")
        raise RuntimeError("🌐 网络错误，请稍后重试") from e
    resp = ImageResponse.model_validate(response.json())
    logger.info(f"[绘图] 响应: {_sanitize_for_log(resp.model_dump(exclude_none=True))}")
    return resp


async def _post_json(client: httpx.AsyncClient, url: str, headers: dict, payload: dict) -> ImageResponse:
    logger.debug(f"[绘图] POST {url}")
    logger.debug(f"[绘图] 请求体: {payload}")
    logger.debug(f"[绘图] headers: {_safe_headers(headers)}")
    return _parse_image_response(await client.post(url, headers=headers, json=payload), url)


def _require_key(backend: str, api_key: str) -> None:
    if needs_api_key(backend) and not api_key:
        raise ValueError("未配置 DRAW_API_KEY")


async def generate_image(
    prompt: str, *, model: str | None = None, size: str | None = None, n: int | None = None
) -> tuple[list[str | Path], dict]:
    cfg = get_config()
    _require_key(cfg.draw_backend, cfg.draw_api_key)
    async with httpx.AsyncClient(**_client_kwargs(cfg)) as client:
        logger.info(f"[绘图] 请求: model={cfg.model}, prompt_len={len(prompt)}, mode=txt2img")
        resp = await _post_json(
            client, cfg.api_url, cfg.headers, _json_payload(cfg, prompt, model=model, size=size, n=n)
        )
    results = _results_from(resp)
    logger.info(f"[绘图] 生成成功: 共 {len(results)} 张")
    return results, _build_usage(resp, model or cfg.model)


async def edit_image(
    prompt: str, image_b64: str, *, model: str | None = None, size: str | None = None, n: int | None = None
) -> tuple[list[str | Path], dict]:
    cfg = get_config()
    if cfg.draw_backend != "openai":
        raise NotImplementedError(
            f"当前后端 {cfg.draw_backend!r} 不支持图生图（仅 openai），请改用 text-to-image 或切换后端。"
        )
    _require_key(cfg.draw_backend, cfg.draw_api_key)

    form_data: dict = {"model": model or cfg.model, "prompt": prompt, "n": str(n or cfg.draw_n or 1)}
    if size:
        form_data["size"] = size
    if cfg.draw_backend == "openai":
        form_data["quality"] = cfg.draw_quality or "standard"

    image_bytes_in = base64.b64decode(image_b64)
    files = {"image": ("image.png", image_bytes_in, "image/png")}
    auth = cfg.headers.get("Authorization")
    headers = {"Authorization": auth} if auth else {}

    logger.debug(f"[绘图] edit_image form_data={form_data} image_size={len(image_bytes_in)} url={cfg.api_url_edits}")
    async with httpx.AsyncClient(**_client_kwargs(cfg)) as client:
        logger.info(f"[绘图] 请求: model={cfg.model}, prompt_len={len(prompt)}, mode=img2img")
        response = await client.post(cfg.api_url_edits, headers=headers, data=form_data, files=files)
        resp = _parse_image_response(response, cfg.api_url_edits)

    results = _results_from(resp)
    logger.info(f"[绘图] 生成成功: 共 {len(results)} 张")
    return results, _build_usage(resp, model or cfg.model)
