from __future__ import annotations

import json
import re

__all__ = ["PublicError", "redact_secrets", "safe_error_message", "sanitize_api_error", "sanitize_error"]


class PublicError(Exception):
    """异常信息可安全展示给用户。其他异常一律不在群聊回显内部细节。"""


_SECRET_RE = re.compile(r"sk-[A-Za-z0-9_\-]{6,}")


def redact_secrets(text: str) -> str:
    return _SECRET_RE.sub("sk-***", text)


_USER_FRIENDLY = {
    "insufficient_quota": "💰 账户余额不足，请联系管理员充值",
    "invalid_api_key": "🔑 API Key 无效，请联系管理员检查配置",
    "rate_limit_exceeded": "🐢 触发上游限流，请稍后再试",
    "billing_hard_limit_reached": "💰 已达账单上限，请联系管理员",
    "content_policy_violation": "🚫 提示词违反内容策略，请调整后重试",
}


def _try_json(text: str) -> dict | None:
    if not text:
        return None
    try:
        data = json.loads(text)
    except json.JSONDecodeError:
        return None
    return data if isinstance(data, dict) else None


def sanitize_error(status: int, body: str) -> str:
    if status in (401, 403):
        return "🔑 鉴权失败，请联系管理员检查 API Key"
    if status == 429:
        return "🐢 请求过于频繁，请稍后再试"
    if status in (400, 422):
        payload = _try_json(body) or {}
        err = payload.get("error") if isinstance(payload.get("error"), dict) else {}
        code = (err or {}).get("code") or payload.get("code") or ""
        if code in _USER_FRIENDLY:
            return _USER_FRIENDLY[code]
        if code:
            return f"❌ 请求被拒绝：{code}"
    if 500 <= status < 600:
        return f"💥 上游服务异常 ({status})，请稍后重试"
    return f"❌ 调用失败 ({status})"


def sanitize_api_error(error: object) -> str:
    """处理 HTTP 200 响应里携带的 ``error`` 体，绝不回显任意 message 字段。"""
    code = ""
    if isinstance(error, dict):
        code = str(error.get("code") or error.get("type") or "")
    if code in _USER_FRIENDLY:
        return _USER_FRIENDLY[code]
    # 只放行短小的字母数字错误码，其他情况给通用提示
    if re.fullmatch(r"[A-Za-z0-9_.-]{1,64}", code):
        return f"❌ 请求被拒绝：{code}"
    return "❌ 上游返回错误，请联系管理员"


def safe_error_message(exc: BaseException) -> str:
    if isinstance(exc, PublicError):
        return redact_secrets(str(exc)) or type(exc).__name__
    return "❌ 生成失败，请稍后重试或联系管理员"
