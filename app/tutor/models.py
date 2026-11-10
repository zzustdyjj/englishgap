from sqlalchemy import Boolean, String, JSON, Integer
from sqlalchemy.orm import Mapped, mapped_column

from ..db import Base


class TutorFeature(Base):
    __tablename__ = 'tutor_features'
    name: Mapped[str] = mapped_column(String(40), primary_key=True)
    enabled: Mapped[bool] = mapped_column(Boolean, default=False)


class LearningEvidence(Base):
    __tablename__ = 'tutor_learning_evidence'
    event_id: Mapped[str] = mapped_column(String(100), primary_key=True)
    source_message_id: Mapped[int] = mapped_column(Integer, index=True)
    kind: Mapped[str] = mapped_column(String(30))
    payload: Mapped[dict] = mapped_column(JSON)
