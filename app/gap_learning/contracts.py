"""Validated model proposals, never trusted account identities."""
from datetime import datetime
from pydantic import BaseModel, ConfigDict, Field
from typing import Literal

Intent = Literal['difficulty', 'error', 'followup', 'exploration', 'enroll', 'control', 'unknown']
Outcome = Literal['explained', 'shadowed', 'hinted', 'independent', 'transfer', 'fail', 'unassessed']


class EvidenceDraft(BaseModel):
    model_config = ConfigDict(extra='forbid')
    source_id: int
    quote: str = Field(min_length=2, max_length=1000)
    context_ids: list[int] = Field(default_factory=list, max_length=16)
    target: str = Field(min_length=1, max_length=200)
    intent: Intent
    outcome: Outcome = 'explained'
    context_signature: str = Field(default='', max_length=120)
    problem_quote: str = Field(default='', max_length=500)
    heard_without_text: bool = False


class ValidatedEvidence(EvidenceDraft):
    source_hashes: dict[str, str]
    occurred_at: datetime


class LearningResult(BaseModel):
    evidence: ValidatedEvidence
    gap_id: int
    batch_id: int | None = None
    strong: bool = True
    episode: str
    review_id: int | None = None


class ReviewContext(BaseModel):
    conversation_id: int
    source_id: int
    call_id: str = ''
    now: datetime
    blocked: bool = False
    explicit_practice: bool = False
