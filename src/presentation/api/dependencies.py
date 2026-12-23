from typing import Annotated

from fastapi import Depends
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from src.application.ports.uow import UnitOfWork
from src.infrastructure.persistence.uow import SQLAlchemyUnitOfWork

_session_factory: async_sessionmaker[AsyncSession] | None = None


def setup(session_factory: async_sessionmaker[AsyncSession]) -> None:
    global _session_factory
    _session_factory = session_factory


def get_uow() -> UnitOfWork:
    assert _session_factory is not None
    return SQLAlchemyUnitOfWork(_session_factory)


UowDep = Annotated[UnitOfWork, Depends(get_uow)]
