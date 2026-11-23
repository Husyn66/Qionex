from datetime import UTC, datetime

from fastapi import APIRouter, HTTPException, status
from sqlalchemy import select
from sqlalchemy.exc import IntegrityError

from app.api.deps import DB, CurrentUser, RedisDep, rate_limit
from app.models import Deal
from app.models.enums import DealStatus, KarmaReason, ModerationStatus
from app.schemas import DealIn, DealOut
from app.services import notifier
from app.services.karma import award
from app.services.links import miniapp_link
from app.services.objects import DEAL_MODELS

router = APIRouter(prefix="/deals", tags=["deals"])

OWNER_KARMA = 3
INITIATOR_KARMA = 1


@router.post(
    "", response_model=DealOut, status_code=status.HTTP_201_CREATED, dependencies=[rate_limit("deal", 20, 86400)]
)
async def create_deal(payload: DealIn, session: DB, user: CurrentUser):
    model = DEAL_MODELS[payload.object_type]
    obj = await session.get(model, payload.object_id)
    if obj is None or obj.status != ModerationStatus.APPROVED:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Объявление не найдено")
    if obj.owner_id == user.id:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, "Нельзя заключить сделку с самим собой")
    deal = Deal(
        initiator_id=user.id,
        counterparty_id=obj.owner_id,
        object_type=payload.object_type,
        object_id=obj.id,
        comment=payload.comment,
        status=DealStatus.PENDING,
    )
    session.add(deal)
    try:
        await session.commit()
    except IntegrityError as exc:
        await session.rollback()
        raise HTTPException(status.HTTP_409_CONFLICT, "Вы уже отметили сделку по этому объявлению") from exc
    await session.refresh(deal)
    await notifier.send_dm(
        obj.owner_id,
        f"🤝 {notifier.user_link(user.id, user.display_name)} отметил(а) сделку с вами. "
        "Подтвердите её в профиле — это добавит карму вам обоим.",
        notifier.kb([[("Открыть профиль", miniapp_link("profile"))]]),
    )
    return deal


async def _get_incoming(session, deal_id: int, user) -> Deal:
    deal = await session.get(Deal, deal_id)
    if deal is None or deal.counterparty_id != user.id:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Сделка не найдена")
    if deal.status != DealStatus.PENDING:
        raise HTTPException(status.HTTP_409_CONFLICT, "Сделка уже обработана")
    return deal


@router.post("/{deal_id}/confirm", response_model=DealOut)
async def confirm_deal(deal_id: int, session: DB, redis: RedisDep, user: CurrentUser):
    deal = await _get_incoming(session, deal_id, user)
    deal.status = DealStatus.CONFIRMED
    deal.confirmed_at = datetime.now(UTC)
    await session.commit()
    # chat_id=0 marks deal-based karma; message_id=deal id keeps it idempotent
    await award(
        session,
        redis,
        giver_id=deal.initiator_id,
        receiver_id=deal.counterparty_id,
        amount=OWNER_KARMA,
        reason=KarmaReason.DEAL,
        chat_id=0,
        message_id=deal.id,
        enforce_limits=False,
    )
    await award(
        session,
        redis,
        giver_id=deal.counterparty_id,
        receiver_id=deal.initiator_id,
        amount=INITIATOR_KARMA,
        reason=KarmaReason.DEAL,
        chat_id=0,
        message_id=deal.id,
        enforce_limits=False,
    )
    deal = (
        await session.execute(select(Deal).where(Deal.id == deal_id).execution_options(populate_existing=True))
    ).scalar_one()
    await notifier.send_dm(deal.initiator_id, f"✅ Сделка подтверждена! +{INITIATOR_KARMA} к карме земляка.")
    return deal


@router.post("/{deal_id}/decline", response_model=DealOut)
async def decline_deal(deal_id: int, session: DB, user: CurrentUser):
    deal = await _get_incoming(session, deal_id, user)
    deal.status = DealStatus.DECLINED
    await session.commit()
    await session.refresh(deal)
    return deal
