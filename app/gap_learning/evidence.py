"""Ground proposed learning in immutable message versions, not model confidence."""
import hashlib
import re
from sqlalchemy import select
from pydantic import ValidationError
from ..models import Message
from ..tutor.models import TranscriptConfirmation
from .contracts import EvidenceDraft, ValidatedEvidence
from .models import GapEvidence
from .rollout import enabled


def digest(text):
    return hashlib.sha256((text or '').encode()).hexdigest()


def text_of(db, msg):
    confirmation = db.scalars(select(TranscriptConfirmation).where(
        TranscriptConfirmation.source_message_id == msg.id
    ).order_by(TranscriptConfirmation.confirmation_message_id.desc())).first()
    return confirmation.resolved_transcript if confirmation else msg.text


def norm(text):
    return re.sub(r'\s+', ' ', (text or '').casefold()).strip()


def validate_evidence(db, draft) -> ValidatedEvidence | None:
    if not enabled():
        return None
    try:
        d = EvidenceDraft.model_validate(draft)
    except (ValidationError, TypeError):
        return None
    src = db.get(Message, d.source_id)
    if not src or src.deleted_at or src.kind=='incomplete' or src.role != 'user' or d.intent in {'unknown','control','exploration'}:
        return None
    text = text_of(db, src)
    if norm(d.quote) not in norm(text):
        return None
    if (d.intent=='difficulty' and re.search('[一-鿿]',text) and not re.search('[A-Za-z]',text)
            and not re.search(r'英语|英文|词|短语|表达|意思|用法|听懂|听出来|怎么说|语法|这句|那句|这里|这个|不懂|不明白|想不起来',text)):
        return None  # Speaking Chinese is not itself evidence of a translation need.
    context = []
    for mid in dict.fromkeys(d.context_ids):
        msg = db.get(Message, mid)
        if not msg or msg.deleted_at or msg.conversation_id != src.conversation_id:
            return None
        context.append(msg)
    explicit_expression=re.search(r'怎么说|如何表达|想表达|用英语|用英文|how (do|can|should) (i|you) say',text,re.I)
    if not context and not explicit_expression and not any(token in norm(text) for token in norm(d.target).split('#')[0].split()):
        return None  # An unresolved deictic reference must not invent a target.
    if d.intent == 'enroll':
        if re.search(r'(语速|偏好|喜欢.*说|叫我|我的名字|speech rate|preference)',text,re.I):
            return None
        if not re.search(r'(记住|记下来|记一下|带我练|练一下|练习|帮我记|remember|memori[sz]e|practi[cs]e|learn this)',text,re.I):
            return None
        if re.search(r'(不用记|别记|只练这次|just this time|do not save)',text,re.I):
            return None
    # Asking why/how or exploring is not an attempted retrieval failure.
    if d.outcome == 'fail':
        forget = re.search(r'(忘了|想不起来|记不起来|不会说|forgot|can.t remember|don.t remember)',text,re.I)
        edits = [e for e in (src.correction or {}).get('edits') or [] if e.get('type')!='zh']
        relevant = bool(d.problem_quote and norm(d.problem_quote) in norm(text)
                        and norm(d.problem_quote) in norm(str(edits)))
        if not forget and not relevant:
            d.outcome = 'unassessed'
    if d.outcome in {'independent','transfer'}:
        from ..tutor.evidence import is_shadowed
        previous = list(db.scalars(select(Message).where(
            Message.conversation_id==src.conversation_id, Message.id<src.id,
            Message.role=='assistant', Message.deleted_at.is_(None)
        ).order_by(Message.id.desc()).limit(2)))
        answer = norm(d.quote)
        if is_shadowed(db,src.id) or any(answer in norm(m.text) for m in previous):
            d.outcome = 'shadowed'
        elif re.search(r'(什么意思|怎么说|怎么用|what does .*mean|how (do|can|should) (i|you) say)',text,re.I):
            d.outcome = 'explained'
    # Display visibility is not currently measured, so never manufacture proof of
    # listening without text from a model-supplied boolean.
    d.heard_without_text = False
    hashes = {str(m.id): digest(text_of(db,m)) for m in [src,*context]}
    return ValidatedEvidence(**d.model_dump(), source_hashes=hashes, occurred_at=src.created_at)


def valid_row(db, row):
    if row.invalid_reason and row.invalid_reason not in {'deleted','edited','restore'}:
        return False
    if row.archived:
        return True
    for key, fingerprint in row.source_hashes.items():
        msg = db.get(Message,int(key))
        if not msg or msg.deleted_at or digest(text_of(db,msg)) != fingerprint:
            return False
    return True


def invalidate_sources(db, source_ids: list[int], reason: str) -> set[int]:
    if not enabled():
        return set()
    keys = set(map(str,source_ids))
    affected=set()
    for row in db.scalars(select(GapEvidence)):
        if keys.intersection(row.source_hashes) and not row.archived:
            row.invalid_reason = '' if reason=='restore' else reason
            affected.add(row.gap_id)
    db.flush()
    from .scheduling import rebuild
    for gid in affected:
        rebuild(db,gid)
    return affected


def purge_sources(db,source_ids,archive=False):
    if not enabled():
        return
    keys=set(map(str,source_ids));affected=set()
    for row in list(db.scalars(select(GapEvidence))):
        if not keys.intersection(row.source_hashes):
            continue
        if archive and valid_row(db,row):
            row.archived=True
            row.source_hashes={}
            row.source_id=0  # SQLite may reuse deleted message IDs; archive is detached.
        elif not row.archived:
            affected.add(row.gap_id);db.delete(row)
    db.flush()
    from .scheduling import rebuild
    for gid in affected:rebuild(db,gid)
