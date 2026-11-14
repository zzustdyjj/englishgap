"""Cohort extraction adapter: intent first, canonical identity second, schedule last."""
from .. import extract, taxonomy, schedule
from ..models import Unit, Message
from .contracts import LearningResult
from .evidence import validate_evidence
from .scheduling import apply_result
from .rollout import enabled
import copy


def add_encounter(gap, conv, batch, before, source_id, **fields):
    """Keep the existing merged card, plus lossless per-source contributions."""
    old = next((e for e in gap.encounters if e.id and e.conversation_id==conv.id
                and e.record_batch_id!=batch.id), None)
    records=copy.deepcopy(old.source_records or {}) if old else {}
    if old is not None and not records:
        records['legacy']={k:copy.deepcopy(getattr(old,k)) for k in extract._MERGE_FIELDS}
    encounter, merged=extract._add_encounter(gap,conv,batch,before,**fields)
    if old is not None:
        before.setdefault(f'enc:{old.id}', {}).setdefault('source_records',copy.deepcopy(old.source_records))
    records[str(source_id)]=copy.deepcopy(fields)
    encounter.source_records=records
    return encounter,merged


def apply_items(db,conv,batch,items,candidates,image_map,audio_map):
    if not enabled():
        return []
    before=dict(batch.before or {});results=[];done=set()
    for item in items if isinstance(items,list) else []:
        if not isinstance(item,dict):
            continue
        ev=validate_evidence(db,item.get('learning'))
        if ev is None:
            continue
        src=db.get(Message,ev.source_id)
        if src.conversation_id!=conv.id:
            continue
        unit_data=dict(item.get('unit') or {})
        utype=unit_data.get('type','expression')
        key=extract.unit_key(utype,unit_data.get('key') or unit_data.get('display') or '')
        # Existing IDs are hints, not permission to merge incompatible senses.
        existing=extract.find_unit_by_key(db,key)
        if existing is None:
            unit_data.pop('existing_unit_id',None)
        elif existing.id:
            unit_data['existing_unit_id']=existing.id
        unit=extract.resolve_unit(db,unit_data,candidates)
        if unit is None:
            continue
        category,label,gtype=taxonomy.normalize(item,unit.unit_type)
        if category=='发音':
            from ..tutor.evidence import allow_extracted_item
            if not allow_extracted_item(db,conv,item,audio_map):
                continue
        strong=ev.intent in {'difficulty','followup','enroll'}
        if unit.ignored and not strong:
            continue
        gap,is_new=extract.find_or_create_gap(db,unit,gtype,item,category,label)
        token=(gap.id,ev.source_id)
        if token in done:
            continue
        done.add(token)
        if not is_new:
            before.setdefault(str(gap.id),schedule.snapshot(gap))
        enc=item.get('encounter') or {}
        level={'independent':'独立说出','transfer':'新场景用对','hinted':'提示下复述'}.get(ev.outcome,'已解释')
        _,merged=add_encounter(gap,conv,batch,before,src.id,
            strength='strong' if strong else 'weak',evidence_kind=ev.intent,
            scene=str(enc.get('scene') or ''),source_text=enc.get('source_text'),
            question=ev.quote,attempts=extract._clean_attempts(enc.get('attempts')),
            clarified=str(enc.get('clarified') or ''),level=level,
            image_path=image_map.get(enc.get('image_ref')),
            audio_path=audio_map.get(enc.get('audio_ref')))
        old=gap.status
        # One daily conversation/target is a conservative practice episode.
        from ..daily import day_key
        episode=f'{conv.id}:{gap.id}:{day_key(ev.occurred_at)}'
        apply_result(db,gap,LearningResult(evidence=ev,gap_id=gap.id,batch_id=batch.id,
                                          strong=strong,episode=episode))
        results.append(dict(gap_id=gap.id,unit=unit.display,gap_type=gap.gap_type,
            category=gap.category,label=gap.label,status=gap.status,is_new=is_new,
            upgraded=old!='active' and gap.status=='active',merged=merged))
    batch.before=before;batch.results=results
    return results


def record_misheard(db,conv,msg,batch):
    """The authenticated button is an observation, not proof a test was failed."""
    from .contracts import ValidatedEvidence
    from .evidence import digest
    if not msg.misheard or msg.deleted_at or msg.role!='assistant':
        return []
    unit=extract.resolve_unit(db,{'type':'expression','key':msg.text,'display':msg.text},[])
    if not unit:return []
    gap,new=extract.find_or_create_gap(db,unit,'听不出',
        {'recall_question':'听原声，理解这句话','answer':msg.text},'听力','不懂')
    before=dict(batch.before or {})
    if not new:before.setdefault(str(gap.id),schedule.snapshot(gap))
    _,merged=add_encounter(gap,conv,batch,before,msg.id,strength='weak',evidence_kind='listening_request',
        scene='用户标记没听懂；尚未区分听音困难与播放条件',source_text=msg.text,
        question='没听懂',attempts=[],clarified='',level='已解释',image_path=None,audio_path=msg.audio_path)
    ev=ValidatedEvidence(source_id=msg.id,quote='用户点击没听懂',target=unit.key[:200],
        intent='difficulty',outcome='unassessed',source_hashes={str(msg.id):digest(msg.text)},
        occurred_at=msg.created_at)
    apply_result(db,gap,LearningResult(evidence=ev,gap_id=gap.id,batch_id=batch.id,
        strong=False,episode=f'misheard:{msg.id}'))
    batch.before=before
    return [dict(gap_id=gap.id,unit=unit.display,gap_type=gap.gap_type,category=gap.category,
        label=gap.label,status=gap.status,is_new=new,upgraded=False,merged=merged)]


def apply_reviews(db,conv,batch,reviews,gaps,pending,results):
    allowed={g.id:g for g in gaps};sources={m.id for m in pending if m.role=='user'}
    from ..models import ReviewAttempt
    from ..daily import day_key
    for raw in reviews if isinstance(reviews,list) else []:
        if not isinstance(raw,dict):
            continue
        gap=allowed.get(raw.get('gap_id'))
        ev=validate_evidence(db,raw.get('learning'))
        if gap is None or ev is None or ev.source_id not in sources:
            continue
        # Asserted listening success is not proof of actual playback.
        if gap.category=='听力':
            ev=ev.model_copy(update={'heard_without_text':False})
        before=schedule.snapshot(gap)
        episode=f'{conv.id}:{gap.id}:{day_key(ev.occurred_at)}'
        changed=apply_result(db,gap,LearningResult(evidence=ev,gap_id=gap.id,
            batch_id=batch.id,strong=True,episode=episode))
        if not changed:
            continue
        verdict={'independent':'pass','transfer':'pass','hinted':'partial','fail':'fail'}.get(ev.outcome)
        if verdict:
            db.add(ReviewAttempt(gap_id=gap.id,mode='chat',answer_text=ev.quote,
                source_message_id=ev.source_id,
                verdict=verdict,ai_verdict=verdict,feedback={'comment':str(raw.get('note') or '')[:300]},
                before=before,record_batch_id=batch.id,conversation_id=conv.id))
        results.append(dict(gap_id=gap.id,unit=gap.unit.display,gap_type=gap.gap_type,
            status=gap.status,is_new=False,upgraded=False,merged=False,
            review=verdict or 'unassessed',due_at=gap.due_at.isoformat() if gap.due_at else None))
    batch.results=list(results)
    return results
