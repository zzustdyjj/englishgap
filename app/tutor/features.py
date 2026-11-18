from .. import release_scope
from .models import TutorFeature

FEATURES = frozenset({'teaching_policy', 'exports', 'preferences', 'audio_control', 'voice_evidence'})


def feature_enabled(db, name: str) -> bool:
    if name not in FEATURES:
        return False
    row = db.get(TutorFeature, name)
    return row.enabled if row is not None else release_scope.public_main()


def set_feature(db, name: str, enabled: bool):
    if name not in FEATURES or not isinstance(enabled, bool):
        raise ValueError('Unknown tutor capability')
    row = db.get(TutorFeature, name)
    if row is None:
        row = TutorFeature(name=name)
        db.add(row)
    row.enabled = enabled
    db.flush()
