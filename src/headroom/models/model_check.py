from datetime import datetime

from sqlalchemy import Integer, String, Text, func
from sqlalchemy.orm import Mapped, mapped_column

from headroom.database import Base, UtcDateTime


class ModelCheckRun(Base):
    """One model check: a Claude model tried on hats whose receipts the owner
    confirmed, scored against those receipts (`services/model_check`).

    `results` holds the per-hat rows as JSON — written after every hat, so a
    run reads back as far as it got. Nothing here is collection data: it is
    the app measuring itself, which is why the backup change-gate ignores the
    table (`collection_fingerprint.EXCLUDED_TABLES`).

    `status` is 'running' until the run ends ('done' or 'failed'). A run the
    process died in stays 'running' on disk; the service reports it as
    interrupted, since only a live process can be running one.
    """

    __tablename__ = "model_check_runs"

    id: Mapped[int] = mapped_column(Integer, primary_key=True, autoincrement=True)
    model_id: Mapped[str] = mapped_column(String(80))
    started_at: Mapped[datetime] = mapped_column(UtcDateTime, server_default=func.now())
    finished_at: Mapped[datetime | None] = mapped_column(UtcDateTime, nullable=True)
    sample_size: Mapped[int] = mapped_column(Integer, default=0)
    status: Mapped[str] = mapped_column(String(20), default="running")
    results: Mapped[str] = mapped_column(Text, default="[]")
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
