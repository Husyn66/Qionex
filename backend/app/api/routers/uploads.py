from fastapi import APIRouter, HTTPException, UploadFile, status

from app.api.deps import DB, CurrentUser, EngineDep, rate_limit
from app.models import ModerationEvent
from app.moderation import Context, Decision, ModerationInput
from app.schemas import UploadOut
from app.services.media import MediaError, process_image, save_image

router = APIRouter(prefix="/uploads", tags=["uploads"])


@router.post(
    "/image",
    response_model=UploadOut,
    status_code=status.HTTP_201_CREATED,
    dependencies=[rate_limit("upload", 30, 3600)],
)
async def upload_image(file: UploadFile, user: CurrentUser, engine: EngineDep, session: DB):
    raw = await file.read()
    try:
        image = process_image(raw)
    except MediaError as exc:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(exc)) from exc
    verdict = await engine.check(ModerationInput(images=[image], context=Context.UPLOAD, strict=True))
    if verdict.decision in (Decision.BLOCK, Decision.REVIEW):
        session.add(
            ModerationEvent(
                user_id=user.id,
                object_type="upload",
                source=verdict.source,
                decision=verdict.decision.value,
                action="rejected",
                categories=verdict.categories,
                score=verdict.score,
                reason=verdict.reason,
                details=verdict.details,
            )
        )
        await session.commit()
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Изображение не прошло модерацию")
    # UNAVAILABLE: the image is re-checked together with the listing when it is submitted.
    return UploadOut(url=save_image(image))
