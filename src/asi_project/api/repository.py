"""Persistence predykcji: tryb sql (SQLAlchemy) i disabled (bez zapisu)."""

from datetime import UTC, datetime
from pathlib import Path
from typing import Any, Literal, Protocol

from sqlalchemy import JSON, DateTime, String, create_engine, func, select
from sqlalchemy.engine import make_url
from sqlalchemy.orm import DeclarativeBase, Mapped, Session, mapped_column


class Base(DeclarativeBase):
    pass


class PredictionRecord(Base):
    """Jedna wykonana predykcja."""

    __tablename__ = "predictions"

    id: Mapped[int] = mapped_column(primary_key=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True), default=lambda: datetime.now(UTC)
    )
    payload: Mapped[dict[str, Any]] = mapped_column(JSON)
    prediction: Mapped[int]
    probability: Mapped[float]
    model_version: Mapped[str] = mapped_column(String(200))


class PredictionRepository(Protocol):
    mode: Literal["sql", "disabled"]

    def save(
        self, payload: dict[str, Any], prediction: int, probability: float, model_version: str
    ) -> None: ...

    def count(self) -> int: ...


class SqlPredictionRepository:
    """Zapis predykcji do bazy SQL (SQLite w Sprincie 4, Postgres w Sprincie 5)."""

    mode: Literal["sql"] = "sql"

    def __init__(self, database_url: str) -> None:
        url = make_url(database_url)
        if url.get_backend_name() == "sqlite" and url.database:
            Path(url.database).parent.mkdir(parents=True, exist_ok=True)
        self.engine = create_engine(url)
        Base.metadata.create_all(self.engine)

    def save(
        self, payload: dict[str, Any], prediction: int, probability: float, model_version: str
    ) -> None:
        record = PredictionRecord(
            payload=payload,
            prediction=prediction,
            probability=probability,
            model_version=model_version,
        )
        with Session(self.engine) as session:
            session.add(record)
            session.commit()

    def count(self) -> int:
        with Session(self.engine) as session:
            return session.scalar(select(func.count()).select_from(PredictionRecord)) or 0


class DisabledPredictionRepository:
    """Tryb bez persistence: predykcje działają, nic nie jest zapisywane."""

    mode: Literal["disabled"] = "disabled"

    def save(
        self, payload: dict[str, Any], prediction: int, probability: float, model_version: str
    ) -> None:
        return None

    def count(self) -> int:
        return 0


def create_repository(
    persistence: Literal["sql", "disabled"], database_url: str
) -> PredictionRepository:
    if persistence == "sql":
        return SqlPredictionRepository(database_url)
    return DisabledPredictionRepository()
