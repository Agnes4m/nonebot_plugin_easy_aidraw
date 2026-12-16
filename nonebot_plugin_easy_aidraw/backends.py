from __future__ import annotations

BACKEND_DEFAULTS: dict[str, dict[str, str]] = {
    "openai": {
        "base": "https://api.openai.com/v1",
        "txt2img": "/images/generations",
        "img2img": "/images/edits",
        "default_model": "gpt-image-2",
    },
    "gemini": {
        "base": "https://generativelanguage.googleapis.com/v1beta",
        "txt2img": "/images/generations",
        "img2img": "/images/edits",
        "default_model": "gemini-pro",
    },
    "sd": {
        "base": "http://localhost:7860/sdapi/v1",
        "txt2img": "/txt2img",
        "img2img": "/img2img",
        "default_model": "sd15",
    },
}

KEY_NEEDED_BACKENDS = frozenset({"openai", "gemini"})

_OPENAI_SUFFIX = {"txt2img": "/images/generations", "img2img": "/images/edits"}


def _normalize_base(url: str) -> str:
    url = url.rstrip("/")
    for suffix in _OPENAI_SUFFIX.values():
        if url.endswith(suffix):
            return url[: -len(suffix)]
    return url


def _ensure_v1(base: str) -> str:
    """如果 base 已含版本段（/v1、/v1beta 等）或 OpenAI 风格路径，就不再补 /v1。"""
    if base.endswith("/v1") or base.endswith("/v1beta"):
        return base
    # 自定义路径（如 http://host/openai）由用户自己控制，不擅自追加 /v1
    if base.rstrip("/").count("/") > 2:  # http://host/path/to 形式
        return base
    return f"{base}/v1"


def _resolve_endpoint(raw_url: str, backend: str, suffix: str) -> str:
    if raw_url:
        if not raw_url.startswith(("http://", "https://")):
            raise ValueError("draw_api_url 必须以 http:// 或 https:// 开头")
        base = _ensure_v1(_normalize_base(raw_url.rstrip("/")))
        return f"{base}{suffix}"
    defaults = BACKEND_DEFAULTS.get(backend)
    if defaults:
        return defaults["base"] + suffix
    raise ValueError("draw_api_url 或 draw_backend 必须设置其一")


def get_endpoint(backend: str, url: str, kind: str) -> str:
    defaults = BACKEND_DEFAULTS.get(backend)
    suffix: str
    if defaults and (s := defaults.get(kind)):
        suffix = s
    else:
        suffix = _OPENAI_SUFFIX.get(kind) or f"/images/{kind}"
    return _resolve_endpoint(url, backend, suffix)


def resolve_edit_url(backend: str, txt2img_url: str, edits_url: str) -> str:
    if edits_url:
        return _resolve_endpoint(edits_url, backend, BACKEND_DEFAULTS.get(backend, {}).get("img2img", "/images/edits"))
    defaults = BACKEND_DEFAULTS.get(backend)
    if not defaults:
        # 未知后端：优先把文生图路径里的 generations 替换为 edits；
        # 若路径里没有该子串，则退到通用的 /images/edits，避免 edit 端点退化成 generate。
        if "/images/generations" in txt2img_url:
            return txt2img_url.replace("/images/generations", "/images/edits")
        return txt2img_url.rstrip("/") + "/images/edits"
    default_base = defaults["base"]
    if txt2img_url and not txt2img_url.startswith(default_base):
        base = _normalize_base(txt2img_url.rstrip("/"))
        if base.endswith("/v1"):
            return f"{base}{defaults['img2img']}"
    return default_base + defaults["img2img"]


def needs_api_key(backend: str) -> bool:
    return backend in KEY_NEEDED_BACKENDS
