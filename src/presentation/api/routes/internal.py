from fastapi import APIRouter

from src.presentation.api.dependencies import UowDep
from src.presentation.api.schemas import DecisionResponse

router = APIRouter(prefix="/internal", tags=["internal"])


@router.get("/decisions/{ad_id}")
async def get_decisions(
    ad_id: int,
    uow: UowDep,
) -> list[DecisionResponse]:
    async with uow:
        records = await uow.decisions.list_for_ad(ad_id)
    return [DecisionResponse.from_entity(record) for record in records]
