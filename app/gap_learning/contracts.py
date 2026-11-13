"""Validated model proposals, never trusted account identities."""
from datetime import datetime
import re
from pydantic import BaseModel, BeforeValidator, ConfigDict, Field
from typing import Annotated, Literal

Intent = Literal['difficulty', 'error', 'followup', 'exploration', 'enroll', 'control', 'unknown']
Outcome = Literal['explained', 'shadowed', 'hinted', 'independent', 'transfer', 'fail', 'unassessed']


def _message_id(value):
    # Providers sometimes copy the display brackets from source references.
    # Accept only one unambiguous ID, never extract digits from arbitrary text.
    if isinstance(value,str):
        match=re.fullmatch(r'(?:([0-9]{1,19})|\[\s*([0-9]{1,19})\s*\])',value.strip())
        if not match:
            raise ValueError('Expected a single message ID')
        value=int(match.group(1) or match.group(2))
    if type(value) is not int or not 0<value<=9223372036854775807:
        raise ValueError('Expected a positive SQLite message ID')
    return value


MessageId = Annotated[int, BeforeValidator(_message_id)]


class EvidenceDraft(BaseModel):
    model_config = ConfigDict(extra='forbid')
    source_id: MessageId
    quote: str = Field(min_length=2, max_length=1000)
    context_ids: list[MessageId] = Field(default_factory=list, max_length=16)
    target: str = Field(min_length=1, max_length=200)
    intent: Intent
    outcome: Outcome = 'explained'
    context_signature: str = Field(default='', max_length=120)
    problem_quote: str = Field(default='', max_length=500)
    heard_without_text: bool = False


class ValidatedEvidence(EvidenceDraft):
    # Trusted dedicated-review events use a negative attempt ID, not a model
    # supplied message reference. Keep that internal ledger contract intact.
    source_id: int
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
