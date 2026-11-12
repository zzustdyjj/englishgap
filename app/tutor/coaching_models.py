"""Append-only teaching observations, separate from explicit preferences and GAPs."""
from datetime import datetime
from sqlalchemy import Integer, JSON, DateTime
from sqlalchemy.orm import Mapped, mapped_column
from ..db import Base


class CoachingObservation(Base):
    __tablename__ = 'tutor_coaching_observations'
    source_id: Mapped[int] = mapped_column(Integer, primary_key=True)
    reply_id: Mapped[int] = mapped_column(Integer)
    context: Mapped[dict] = mapped_column(JSON)
    result: Mapped[dict] = mapped_column(JSON)
    sources: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=datetime.now)
