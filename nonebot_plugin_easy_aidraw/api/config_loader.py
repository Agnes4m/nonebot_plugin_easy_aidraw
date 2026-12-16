from __future__ import annotations

from typing import TYPE_CHECKING

from nonebot import get_driver
from nonebot.compat import type_validate_python

from ..env_config import EnvConfig
from .filters import match_nsfw

if TYPE_CHECKING:
    from nonebot.adapters import Event

__all__ = ["check_nsfw", "check_whitelist_blacklist", "get_config"]

__config_cache: EnvConfig | None = None


def get_config() -> EnvConfig:
    global __config_cache
    if __config_cache is None:
        data = dict(get_driver().config)
        # .env 中裸数字群号会被 python-dotenv 解析成 int，List[str] 校验前先归一为字符串。
        group_list = data.get("draw_group_list")
        if group_list:
            data["draw_group_list"] = [str(x) for x in group_list]
        __config_cache = type_validate_python(EnvConfig, data)
    return __config_cache


def check_whitelist_blacklist(event: Event) -> tuple[bool, str]:
    cfg = get_config()
    user_id = event.get_user_id()
    if cfg.draw_whitelist_mode:
        return (user_id in cfg.draw_whitelist, "不在白名单中")
    return (user_id not in cfg.draw_blacklist, "在黑名单中")


def check_group_access(event: Event) -> tuple[bool, str]:
    """群聊级黑白名单：从会话 ID（group_xxx / channel_xxx）提取群号判断。"""
    cfg = get_config()
    session_id = event.get_session_id() or ""
    parts = session_id.split("_")
    # OneBot/QQ 群会话 ID 形如 group_{群号}_{用户ID}，群号在下标 1。
    group_id = parts[1] if len(parts) >= 2 and parts[0] in ("group", "channel") else session_id
    allowed_list = [str(x) for x in cfg.draw_group_list]
    if cfg.draw_group_mode == "whitelist":
        return (group_id in allowed_list, "本群不在绘图白名单中")
    return (group_id not in allowed_list, "本群在绘图黑名单中")


def check_nsfw(prompt: str) -> tuple[bool, str | None]:
    cfg = get_config()
    return match_nsfw(
        prompt,
        keywords=cfg.draw_nsfw_keywords,
        enabled=cfg.draw_nsfw_enabled,
    )
