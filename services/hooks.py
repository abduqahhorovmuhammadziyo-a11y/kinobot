"""Asosiy bot funksiyalariga siklik importlarsiz murojaat qilish uchun hooklar."""

from typing import Any, Awaitable, Callable


class RuntimeHooks:
    bot_username: str | None = None
    pass_gate: Callable[[int, int], Awaitable[bool]] | None = None
    check_subscription: Callable[[int], Awaitable[bool]] | None = None
    get_missing_sponsors: Callable[..., Awaitable[list[dict]]] | None = None
    can_access: Callable[[int, int], bool] | None = None
    can_forward: Callable[[int, int], bool] | None = None
    deliver_content: Callable[[int, str, int], Awaitable[Any]] | None = None
    send_premium_offer: Callable[..., Awaitable[Any]] | None = None
    begin_feedback: Callable[..., Awaitable[Any]] | None = None
    begin_premium_order: Callable[..., Awaitable[Any]] | None = None
    tier_label: Callable[[int], str] | None = None
    fmt_time: Callable[[int], str] | None = None
    fmt_price: Callable[[int], str] | None = None
    announce_movie_photo: Callable[[str], Awaitable[str]] | None = None
    announce_custom_movie_post: Callable[[str, str], Awaitable[str]] | None = None
    send_daily_digest: Callable[..., Awaitable[dict]] | None = None


hooks = RuntimeHooks()
