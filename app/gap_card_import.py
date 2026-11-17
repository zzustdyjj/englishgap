"""Import a completed nightly GAP report into the account's existing GAP library."""

import hashlib
import json
from collections import Counter, defaultdict
from datetime import date, datetime, time, timedelta
from difflib import SequenceMatcher
from pathlib import Path
import re
import unicodedata

from sqlalchemy import select
from sqlalchemy.orm import selectinload

from . import markers, taxonomy
from .db import Base
from .models import Encounter, Gap, GapCard, Message, Unit
from .night_gap_scope import account_name
from sqlalchemy import JSON, String
from sqlalchemy.orm import Mapped, mapped_column


class GapAgentDay(Base):
    __tablename__ = 'gap_agent_days'

    day: Mapped[str] = mapped_column(String(10), primary_key=True)
    snapshot: Mapped[str] = mapped_column(String(64))
    stats: Mapped[dict] = mapped_column(JSON)


def normalized(value):
    value = unicodedata.normalize('NFKC', value or '').casefold()
    return ' '.join(re.findall(r"[\w'’]+", value))


def window(day):
    start = datetime.combine(date.fromisoformat(day), time(4))
    return start, start + timedelta(days=1)


def read_completed(root, path, account='first001'):
    root, path = Path(root).resolve(), Path(path).resolve()
    if path.parent != root or not path.name.startswith(f'{account}-'):
        raise ValueError('GAP 报告不在账号的整理目录内')
    state = json.loads((path / 'state.json').read_text(encoding='utf-8'))
    report = json.loads((path / 'extraction/report.json').read_text(encoding='utf-8'))
    review = json.loads((path / 'review/02-reviewed.json').read_text(encoding='utf-8'))
    metrics = json.loads((path / 'review/03-metrics.json').read_text(encoding='utf-8'))
    snapshot = state.get('snapshot', '')
    if (state.get('status') != 'complete' or not re.fullmatch('[a-f0-9]{64}', snapshot)
            or report['summary'].get('input_sha256') != snapshot or not report['summary'].get('ready_for_review')
            or not isinstance(review.get('gaps'), list) or metrics.get('after') != len(review['gaps'])):
        raise ValueError('GAP 报告尚未完成或验收文件不一致')
    day = date.fromisoformat(report['day']).isoformat()
    if day != metrics['day'] or not path.name.startswith(f'{account}-{day}-'):
        raise ValueError('GAP 报告日期不一致')
    return day, snapshot, review['gaps']


def as_card(candidate, messages):
    ids = candidate.get('evidence_ids')
    title = candidate.get('title')
    category, subtype = candidate.get('category'), candidate.get('subtype')
    if (not isinstance(title, str) or not title.strip() or len(title) > 120
            or category not in (*taxonomy.CATEGORIES, '其他')
            or not isinstance(subtype, str) or not isinstance(ids, list) or not ids
            or any(type(mid) is not int or mid not in messages or messages[mid].role != 'user' for mid in ids)):
        raise ValueError('卡片标题、类型或用户出处无效')
    sources = [{'message_id': mid, 'revision': messages[mid].revision} for mid in dict.fromkeys(ids)]
    conversations = {messages[mid].conversation_id for mid in ids}
    refs = []
    contents = []
    recorded = candidate.get('content', [])
    for ref, previous in zip(candidate.get('answer_refs', []), recorded, strict=True):
        mid, selected = ref.get('message_id'), ref.get('paragraphs')
        message = messages.get(mid) if type(mid) is int else None
        if (message is None or message.role != 'assistant' or message.conversation_id not in conversations
                or not isinstance(selected, list) or not selected or any(type(i) is not int for i in selected)):
            raise ValueError('回答出处无效')
        paragraphs = [p for p in re.split(r'\n[ \t]*\n', markers.strip(message.text).strip()) if p.strip()]
        if len(set(selected)) != len(selected) or any(not 1 <= i <= len(paragraphs) for i in selected):
            raise ValueError('回答段落无效')
        answer = '\n\n'.join(paragraphs[i - 1] for i in sorted(selected))
        if previous.get('message_id') != mid or previous.get('text') != answer:
            raise ValueError('白天回复与报告中的引用原文不一致')
        refs.append({'message_id': mid, 'revision': message.revision, 'paragraphs': sorted(selected)})
        contents.append(answer)
    return {'title': title.strip(), 'category': category, 'subtype': subtype[:80], 'sources': sources,
            'answer_refs': refs}, '\n\n'.join(contents)


def existing_sources(gap, origins):
    result = {ref['message_id'] for ref in gap.card.sources or []} if gap.card else set()
    for event in gap.encounters:
        result.update(int(key) for key in (event.source_records or {}) if str(key).isdecimal())
        quotes = [event.question, *(attempt.get('text') for attempt in event.attempts or [] if isinstance(attempt, dict))]
        for quote in quotes:
            anchor = normalized(quote)
            if len(anchor) >= 5:
                result.update(origins.get((event.conversation_id, anchor), ()))
            legacy = re.match(r'^想表达\s*[:：]\s*(.+)$', quote or '', re.DOTALL)
            if legacy:
                anchor = normalized(legacy[1])
                candidates = origins.get((event.conversation_id, anchor), ())
                if len(anchor) >= 5 and len(candidates) == 1:
                    result.update(candidates)
    return result


def same_target(needle, haystack):
    latin = re.findall(r"[a-z0-9'’]+", needle)
    if not latin or len(' '.join(latin)) < 3 or any('\u4e00' <= char <= '\u9fff' for char in needle):
        return False
    title_tokens = ' '.join(re.findall(r"[a-z0-9'’]+", haystack))
    return f" {' '.join(latin)} " in f' {title_tokens} '


def wording_overlap(left, right):
    if min(len(left), len(right)) < 8:
        return 0
    if (left in right or right in left) and min(len(left), len(right)) / max(len(left), len(right)) >= 0.52:
        return 1
    return SequenceMatcher(None, left, right, autojunk=False).ratio()


def match_score(gap, card, questions, exact_source):
    category = (gap.card.category if gap.card else gap.category) or taxonomy.guess_category(gap.unit.unit_type, gap.gap_type)
    if category != card['category'] and not exact_source:
        return 0
    title = normalized(card['title'])
    target = normalized(gap.card.title if gap.card else gap.unit.display)
    recall = normalized(gap.recall_question)
    if title in {target, recall}:
        return 110 + 10 * exact_source
    observed = [normalized(e.question) for e in gap.encounters if e.question]
    similarity = max((wording_overlap(s, q) for s in [recall, *observed] for q in questions), default=0)
    if same_target(target, title):
        return 80 + 12 * exact_source + int(similarity * 15)
    familiarity = max(wording_overlap(title, recall), wording_overlap(title, target))
    if familiarity >= 0.75 or similarity >= 0.86:
        return 64 + 12 * exact_source + int(max(familiarity, similarity) * 15)
    return 0


def label_for(category, subtype):
    if category == '表达':
        return '说不出'
    return '分不清' if '辨析' in subtype else '不懂'


def save_day(db, day, snapshot, candidates):
    """One transaction per day. The caller owns commit and rollback."""
    if account_name() is None:
        raise ValueError('GAP 整理只允许 first001 和 cheng')
    receipt = db.get(GapAgentDay, day)
    if receipt and receipt.snapshot == snapshot:
        return {**receipt.stats, 'reused': True}

    start, end = window(day)
    messages = {m.id: m for m in db.scalars(select(Message).where(
        Message.created_at >= start, Message.created_at < end, Message.deleted_at.is_(None)))}
    existing = list(db.scalars(select(Gap).options(selectinload(Gap.unit), selectinload(Gap.card),
                                                    selectinload(Gap.encounters))))
    origins = defaultdict(set)
    for m in messages.values():
        if m.role == 'user':
            origins[(m.conversation_id, normalized(m.text))].add(m.id)
    anchored = defaultdict(set)
    by_conversation = defaultdict(set)
    exact = defaultdict(set)
    for gap in existing:
        for mid in existing_sources(gap, origins):
            anchored[mid].add(gap)
        for event in gap.encounters:
            if event.conversation_id:
                by_conversation[event.conversation_id].add(gap)
        if gap.card:
            exact[(gap.card.category, gap.card.subtype, normalized(gap.card.title))].add(gap)

    prepared = []
    stats = Counter(total=len(candidates), matched=0, created=0, held=0, invalid=0, without_answer=0)
    for item in candidates:
        try:
            prepared.append(as_card(item, messages))
        except (TypeError, ValueError, KeyError, AttributeError):
            stats['invalid'] += 1
    sums = Counter(ref['message_id'] for card, _ in prepared for ref in card['sources'])
    changed = set()
    for card, answer in prepared:
        ids = [ref['message_id'] for ref in card['sources']]
        category = card['category']
        title = normalized(card['title'])
        source_matches = set().union(*(anchored[mid] for mid in ids))
        same_conversation = set().union(*(by_conversation[messages[mid].conversation_id] for mid in ids))
        identity = (category, card['subtype'], title)
        matches = exact[identity] & source_matches
        if not matches:
            questions = [normalized(messages[mid].text) for mid in ids]
            scores = {gap: match_score(gap, card, questions, gap in source_matches)
                      for gap in (same_conversation | source_matches) - changed if not gap.card}
            if best := max(scores.values(), default=0):
                matches = {gap for gap, score in scores.items() if score == best}
            elif len(ids) == 1 and sums[ids[0]] == 1 and len(source_matches) == 1:
                gap = next(iter(source_matches))
                if not gap.card and gap.category == category and gap not in changed:
                    matches.add(gap)
        if not matches and not source_matches:
            matches = set(exact[identity])
        if len(matches) > 1 or (not matches and source_matches):
            stats['held'] += 1
            continue
        if matches:
            gap = next(iter(matches))
            stats['matched'] += 1
        else:
            # Full title and scope key avoids conflating different senses of the same word.
            key = 'night-gap:' + hashlib.sha256('\0'.join(identity).encode('utf-8')).hexdigest()
            unit = db.scalar(select(Unit).where(Unit.key == key))
            if unit is None:
                unit = Unit(key=key, unit_type=taxonomy.CATEGORY_UNIT.get(category, 'expression'), display=card['title'])
                db.add(unit)
            role = label_for(category, card['subtype'])
            gap = Gap(unit=unit, category=category, label=role, gap_type=taxonomy.gap_type_of(category, role),
                      skills=taxonomy.skills_of(category), recall_question=card['title'], answer=answer,
                      created_at=min(messages[mid].created_at for mid in ids))
            db.add(gap)
            for mid in ids:
                src = messages[mid]
                gap.encounters.append(Encounter(conversation_id=src.conversation_id, question=src.text,
                                                image_path=src.image_path,
                                                audio_path=None if category == '听力' else src.audio_path,
                                                source_records={str(mid): {'question': src.text}}, created_at=src.created_at))
            stats['created'] += 1
        if not answer:
            stats['without_answer'] += 1
        if gap.card is None:
            gap.card = GapCard(**card)
        else:
            prior = {ref['message_id']: ref for ref in gap.card.sources or []}
            # Latest valid evidence comes first; older encounters remain traceable.
            incoming = {ref['message_id']: ref for ref in card['sources']}
            card['sources'] = list({**incoming, **{key: val for key, val in prior.items() if key not in incoming}}.values())
            for field, value in card.items():
                setattr(gap.card, field, value)
        changed.add(gap)
        for mid in ids:
            anchored[mid].add(gap)
            by_conversation[messages[mid].conversation_id].add(gap)
        exact[identity].add(gap)
    stats = dict(stats)
    if receipt:
        receipt.snapshot, receipt.stats = snapshot, stats
    else:
        db.add(GapAgentDay(day=day, snapshot=snapshot, stats=stats))
    db.flush()
    return stats


def import_completed(db, root, path, expected_snapshot):
    account = account_name()
    if account is None:
        raise ValueError('GAP 整理只允许 first001 和 cheng')
    day, snapshot, cards = read_completed(root, path, account)
    if expected_snapshot != snapshot:
        raise ValueError('报告使用了过期的原对话快照')
    return save_day(db, day, snapshot, cards)
