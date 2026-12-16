from __future__ import annotations

from functools import lru_cache

__all__ = ["match_nsfw", "normalize_text"]


@lru_cache(maxsize=1)
def _opencc_converter():
    try:
        from opencc import OpenCC  # type: ignore
    except Exception:
        return None
    try:
        return OpenCC("t2s")
    except Exception:
        return None


def normalize_text(text: str) -> str:
    cc = _opencc_converter()
    return (cc.convert(text) if cc else text).lower()


def match_nsfw(prompt: str, *, keywords: list[str], enabled: bool) -> tuple[bool, str | None]:
    if not enabled or not prompt:
        return False, None
    norm = normalize_text(prompt)
    for kw in keywords or ():
        # 关键词也做同样的简繁归一，保证「裸體」能命中简体 prompt 的「裸体」等
        if kw and normalize_text(kw) in norm:
            return True, kw
    return False, None
