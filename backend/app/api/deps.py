from __future__ import annotations

from collections.abc import AsyncIterator
from typing import Annotated

from fastapi import Depends, Header, HTTPException, Request, status
from redis.asyncio import Redis
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.core.redis import redis as redis_client
from app.core.security import InitDataError, WebAppUser, validate_init_data
from app.db.session import SessionFactory
from app.models import User
from app.moderation import ModerationEngine
from app.moderation.antispam import hit_rate_limit
from app.services.users import upsert_user

SEEN_TTL = 300


async def get_db() -> AsyncIterator[AsyncSession]:
    async with SessionFactory() as session:
        yield session


def get_redis() -> Redis:
    return redis_client


def get_engine(request: Request) -> ModerationEngine:
    return request.app.state.moderation_engine


DB = Annotated[AsyncSession, Depends(get_db)]
RedisDep = Annotated[Redis, Depends(get_redis)]
EngineDep = Annotated[ModerationEngine, Depends(get_engine)]


async def current_user(
    session: DB,
    redis: RedisDep,
    authorization: Annotated[str | None, Header()] = None,
) -> User:
    """Authenticate the Mini App user via `Authorization: tma <initData>`."""
    if not authorization:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Missing Authorization header")
    scheme, _, payload = authorization.partition(" ")
    scheme = scheme.lower()
    if scheme == "dev" and settings.is_dev and settings.dev_auth_bypass:
        tg_user = WebAppUser(id=int(payload or 1), first_name="Dev", username="dev_user", language_code="ru")
    elif scheme == "tma":
        try:
            init = validate_init_data(payload, settings.bot_token, max_age_seconds=settings.init_data_ttl_seconds)
        except InitDataError as exc:
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, f"Invalid init data: {exc}") from exc
        tg_user = init.user
    else:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Unsupported authorization scheme")

    user: User | None = None
    if await redis.set(f"api:seen:{tg_user.id}", 1, ex=SEEN_TTL, nx=True):
        user = await upsert_user(session, tg_user, photo_url=tg_user.photo_url)  # type: ignore[arg-type]
    else:
        user = await session.get(User, tg_user.id)
        if user is None:
            user = await upsert_user(session, tg_user, photo_url=tg_user.photo_url)  # type: ignore[arg-type]
    if user.is_banned:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Ваш аккаунт заблокирован в сообществе")
    return user


CurrentUser = Annotated[User, Depends(current_user)]


async def admin_user(user: CurrentUser) -> User:
    if not (user.is_admin or user.id in settings.admin_ids):
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Admins only")
    return user


AdminUser = Annotated[User, Depends(admin_user)]


def rate_limit(bucket: str, limit: int, window_seconds: int):
    async def dependency(user: CurrentUser, redis: RedisDep) -> None:
        if user.is_admin:
            return
        if await hit_rate_limit(redis, f"rl:{bucket}:{user.id}", limit, window_seconds):
            raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, "Слишком много запросов, попробуйте позже")

    return Depends(dependency)
