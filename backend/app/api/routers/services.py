from typing import Annotated

from fastapi import APIRouter, HTTPException, Query, status
from sqlalchemy import or_, select

from app.api.common import (
    get_owned_or_404,
    get_visible_or_404,
    paginate,
    submit_for_moderation,
    track_view,
    validate_geo,
    validate_photo,
)
from app.api.deps import DB, CurrentUser, EngineDep, RedisDep, rate_limit
from app.models import Review, ServiceProvider
from app.models.enums import ModerationStatus, ServiceCategory
from app.schemas import (
    Page,
    ReviewIn,
    ReviewOut,
    ServiceDetail,
    ServiceIn,
    ServiceOut,
    SubmitResult,
)

router = APIRouter(prefix="/services", tags=["services"])


@router.get("", response_model=Page[ServiceOut])
async def list_services(
    session: DB,
    _: CurrentUser,
    country_id: int | None = None,
    city_id: int | None = None,
    category: ServiceCategory | None = None,
    q: Annotated[str | None, Query(max_length=80)] = None,
    verified: bool | None = None,
    offset: Annotated[int, Query(ge=0)] = 0,
    limit: Annotated[int, Query(ge=1, le=50)] = 20,
):
    stmt = select(ServiceProvider).where(ServiceProvider.status == ModerationStatus.APPROVED)
    if country_id:
        stmt = stmt.where(ServiceProvider.country_id == country_id)
    if city_id:
        stmt = stmt.where(ServiceProvider.city_id == city_id)
    if category:
        stmt = stmt.where(ServiceProvider.category == category)
    if verified:
        stmt = stmt.where(ServiceProvider.is_verified.is_(True))
    if q:
        like = f"%{q.strip()}%"
        stmt = stmt.where(or_(ServiceProvider.name.ilike(like), ServiceProvider.description.ilike(like)))
    stmt = stmt.order_by(
        ServiceProvider.is_verified.desc(),
        ServiceProvider.rating_avg.desc(),
        ServiceProvider.rating_count.desc(),
        ServiceProvider.id.desc(),
    )
    items, total = await paginate(session, stmt, offset, limit)
    return Page[ServiceOut](items=items, total=total, offset=offset, limit=limit)


@router.get("/{service_id}", response_model=ServiceDetail)
async def get_service(service_id: int, session: DB, redis: RedisDep, user: CurrentUser):
    provider = await get_visible_or_404(session, ServiceProvider, service_id, user)
    await track_view(session, redis, ServiceProvider, provider, user)
    reviews = (
        (
            await session.execute(
                select(Review)
                .where(Review.provider_id == provider.id, Review.status == ModerationStatus.APPROVED)
                .order_by(Review.created_at.desc())
                .limit(50)
            )
        )
        .scalars()
        .unique()
        .all()
    )
    mine = (
        await session.execute(select(Review).where(Review.provider_id == provider.id, Review.author_id == user.id))
    ).scalar_one_or_none()
    detail = ServiceDetail.model_validate(provider)
    detail.reviews = [ReviewOut.model_validate(r) for r in reviews]
    detail.my_review = ReviewOut.model_validate(mine) if mine else None
    return detail


@router.post(
    "", response_model=SubmitResult, status_code=status.HTTP_201_CREATED, dependencies=[rate_limit("create", 10, 3600)]
)
async def create_service(payload: ServiceIn, session: DB, redis: RedisDep, engine: EngineDep, user: CurrentUser):
    await validate_geo(session, payload.country_id, payload.city_id)
    validate_photo(payload.photo_url)
    provider = ServiceProvider(owner_id=user.id, **payload.model_dump())
    return await submit_for_moderation(session, redis, engine, provider)


@router.put("/{service_id}", response_model=SubmitResult, dependencies=[rate_limit("create", 10, 3600)])
async def update_service(
    service_id: int, payload: ServiceIn, session: DB, redis: RedisDep, engine: EngineDep, user: CurrentUser
):
    provider = await get_owned_or_404(session, ServiceProvider, service_id, user)
    await validate_geo(session, payload.country_id, payload.city_id)
    validate_photo(payload.photo_url)
    for key, value in payload.model_dump().items():
        setattr(provider, key, value)
    return await submit_for_moderation(session, redis, engine, provider)


@router.delete("/{service_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_service(service_id: int, session: DB, user: CurrentUser):
    provider = await get_owned_or_404(session, ServiceProvider, service_id, user)
    provider.status = ModerationStatus.ARCHIVED
    await session.commit()


@router.post(
    "/{service_id}/reviews",
    response_model=SubmitResult,
    status_code=status.HTTP_201_CREATED,
    dependencies=[rate_limit("review", 20, 86400)],
)
async def review_service(
    service_id: int, payload: ReviewIn, session: DB, redis: RedisDep, engine: EngineDep, user: CurrentUser
):
    provider = await get_visible_or_404(session, ServiceProvider, service_id, user)
    if provider.owner_id == user.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Нельзя оставить отзыв самому себе")
    review = (
        await session.execute(select(Review).where(Review.provider_id == provider.id, Review.author_id == user.id))
    ).scalar_one_or_none()
    if review is None:
        review = Review(provider_id=provider.id, author_id=user.id, rating=payload.rating, text=payload.text)
    else:
        review.rating, review.text = payload.rating, payload.text
    result = await submit_for_moderation(session, redis, engine, review)
    if review.status == ModerationStatus.APPROVED:
        from app.services.content_moderation import recalc_rating

        await recalc_rating(session, provider.id)
        await session.commit()
    return result
