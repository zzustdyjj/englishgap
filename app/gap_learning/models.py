"""All rows live in the existing tenant-local database, not a shared user table."""
from datetime import datetime
from sqlalchemy import JSON, String, Text, Integer
from sqlalchemy.orm import Mapped, mapped_column
from ..db import Base


class GapEvidence(Base):
    __tablename__ = 'gap_learning_evidence'
    id: Mapped[str] = mapped_column(String(64), primary_key=True)
    gap_id: Mapped[int] = mapped_column(index=True)
    source_id: Mapped[int] = mapped_column(index=True)
    batch_id: Mapped[int | None] = mapped_column(index=True)
    episode: Mapped[str] = mapped_column(String(120), index=True)
    payload: Mapped[dict] = mapped_column(JSON)
    source_hashes: Mapped[dict] = mapped_column(JSON)
    occurred_at: Mapped[datetime] = mapped_column(index=True)
    invalid_reason: Mapped[str] = mapped_column(String(80), default='')
    archived: Mapped[bool] = mapped_column(default=False)
    version: Mapped[str] = mapped_column(String(40), default='gap-learning-v1')


class GapLearningState(Base):
    __tablename__ = 'gap_learning_state'
    gap_id: Mapped[int] = mapped_column(primary_key=True)
    baseline: Mapped[dict] = mapped_column(JSON)


class ReviewOpportunity(Base):
    __tablename__ = 'gap_review_opportunities'
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    gap_id: Mapped[int] = mapped_column(index=True)
    source_id: Mapped[int] = mapped_column(unique=True)
    conversation_id: Mapped[int] = mapped_column(index=True)
    mode: Mapped[str] = mapped_column(String(20))
    question: Mapped[str] = mapped_column(Text)
    created_at: Mapped[datetime] = mapped_column(default=datetime.now, index=True)
    output_id: Mapped[int | None] = mapped_column()
    state: Mapped[str] = mapped_column(String(20), default='reserved')
    turn_index: Mapped[int] = mapped_column(Integer)


class ReviewControl(Base):
    __tablename__ = 'gap_review_controls'
    key: Mapped[str] = mapped_column(String(100), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)
