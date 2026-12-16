from __future__ import annotations

from typing import TYPE_CHECKING

from nonebot import get_driver
from nonebot.compat import type_validate_python

from ..env_config import EnvConfig
from .filters import match_nsfw

if TYPE_CHECKING:
    from nonebot.adapters import Event

__all__ = ["check_access", "check_nsfw", "get_config"]

__config_cache: EnvConfig | None = None


def get_config() -> EnvConfig:
    global __config_cache
    if __config_cache is None:
        data = dict(get_driver().config)
        __config_cache = type_validate_python(EnvConfig, data)
    return __config_cache


def check_access(event: Event) -> tuple[bool, str]:
    """统一访问控制：白/黑名单同时接受用户号和群号。

    - 黑名单优先：用户号或群号命中任一即拒绝。
    - 白名单非空时，用户号或群号命中任一才放行，否则拒绝。
    - 两个名单都为空时不限制。
    """
    cfg = get_config()
    user_id = event.get_user_id()
    session_id = event.get_session_id() or ""
    parts = session_id.split("_")
    # OneBot/QQ 群会话 ID 形如 group_{群号}_{用户ID}，群号在下标 1。
    group_id = parts[1] if len(parts) >= 2 and parts[0] in ("group", "channel") else session_id

    # 黑名单优先：命中任一即拒绝。
    if user_id in cfg.draw_blacklist or (group_id and group_id in cfg.draw_blacklist):
        return (False, "在绘图黑名单中")
    # 白名单非空时，命中任一才放行。
    if cfg.draw_whitelist:
        if user_id in cfg.draw_whitelist or (group_id and group_id in cfg.draw_whitelist):
            return (True, "")
        return (False, "不在绘图白名单中")
    return (True, "")


def check_nsfw(prompt: str) -> tuple[bool, str | None]:
    cfg = get_config()
    return match_nsfw(
        prompt,
        keywords=cfg.draw_nsfw_keywords,
        enabled=cfg.draw_nsfw_enabled,
    )
