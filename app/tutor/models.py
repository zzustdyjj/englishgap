from sqlalchemy import Boolean, String, JSON, Integer, UniqueConstraint, DateTime
from datetime import datetime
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


class PreferenceOperation(Base):
    __tablename__ = 'tutor_preference_operations'
    revision: Mapped[int] = mapped_column(Integer, primary_key=True)
    operation_id: Mapped[str] = mapped_column(String(100), unique=True)
    scope: Mapped[str] = mapped_column(String(20), index=True)
    scope_key: Mapped[str] = mapped_column(String(200), index=True)
    source_message_id: Mapped[int] = mapped_column(Integer)
    values: Mapped[dict] = mapped_column(JSON)


class AudioSentence(Base):
    __tablename__ = 'tutor_audio_sentences'
    __table_args__ = (UniqueConstraint('reply_id', 'ordinal'),)
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    reply_id: Mapped[str] = mapped_column(String(100), index=True)
    conversation_id: Mapped[int] = mapped_column(Integer, index=True)
    source_message_id: Mapped[int] = mapped_column(Integer)
    message_id: Mapped[int | None] = mapped_column(Integer, index=True)
    ordinal: Mapped[int] = mapped_column(Integer)
    text: Mapped[str] = mapped_column(String)
    file_path: Mapped[str] = mapped_column(String(100))
    duration_ms: Mapped[int] = mapped_column(Integer)
    complete: Mapped[bool] = mapped_column(Boolean)


class HeardPosition(Base):
    __tablename__ = 'tutor_heard_positions'
    device_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    call_id: Mapped[str] = mapped_column(String(80), primary_key=True)
    conversation_id: Mapped[int] = mapped_column(Integer)
    sentence_id: Mapped[str] = mapped_column(String(32))
    offset_ms: Mapped[int] = mapped_column(Integer)
    sequence: Mapped[int] = mapped_column(Integer)
    ended: Mapped[bool] = mapped_column(Boolean)


class AudioAnalysis(Base):
    __tablename__ = 'tutor_audio_analysis'
    id: Mapped[str] = mapped_column(String(32), primary_key=True)
    target_audio_id: Mapped[str] = mapped_column(String(60), index=True)
    conversation_id: Mapped[int] = mapped_column(Integer, index=True)
    consent_source_message_id: Mapped[int] = mapped_column(Integer)
    purpose: Mapped[str] = mapped_column(String(40))
    result: Mapped[dict] = mapped_column(JSON)


class WordAlignment(Base):
    __tablename__ = 'tutor_word_alignment'
    sentence_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    tokens: Mapped[list] = mapped_column(JSON)


class TranscriptConfirmation(Base):
    __tablename__ = 'tutor_transcript_confirmation'
    analysis_id: Mapped[str] = mapped_column(String(32), primary_key=True)
    source_message_id: Mapped[int] = mapped_column(Integer, index=True)
    confirmation_message_id: Mapped[int] = mapped_column(Integer)
    original_transcript: Mapped[str] = mapped_column(String)
    resolved_transcript: Mapped[str] = mapped_column(String)


class TutorPlanRecord(Base):
    __tablename__ = 'tutor_plan_records'
    id: Mapped[str] = mapped_column(String(32),primary_key=True)
    conversation_id: Mapped[int] = mapped_column(Integer,index=True)
    device_id: Mapped[str] = mapped_column(String(80),index=True)
    call_id: Mapped[str] = mapped_column(String(80))
    source_message_id: Mapped[int] = mapped_column(Integer,index=True)
    status: Mapped[str] = mapped_column(String(20))
    revision: Mapped[int] = mapped_column(Integer)
    next_step: Mapped[int] = mapped_column(Integer)
    plan: Mapped[dict] = mapped_column(JSON)
    topic: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime,default=datetime.now)
