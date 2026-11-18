import pytest
from sqlalchemy import create_engine
from sqlalchemy.orm import Session

from app import accounts, config, learning_notes, maintenance_rollout, night_gap_job, night_gap_scope, omni_output
from app import tenant, voice_intent_rollout, voice_rollout
from app.db import Base
from app.gap_learning import rollout
from app.tutor import coaching, features, jev_choice


@pytest.fixture
def public_accounts(tmp_path, monkeypatch):
    monkeypatch.setattr(config, "STORAGE_ROOT", tmp_path)
    monkeypatch.setattr(config, "ACCOUNTS_ENABLED", True)
    monkeypatch.setenv("ENGLISHGAP_PUBLIC_MAIN", "1")
    monkeypatch.setenv("ENGLISHGAP_NIGHT_PUBLIC_FROM", "2026-11-18")
    monkeypatch.setenv("ENGLISHGAP_NIGHT_REPORT_ROOT", str(tmp_path / "night-reports"))
    monkeypatch.setenv("ENGLISHGAP_CHANNEL", "stable")
    monkeypatch.setenv("VOICE_UNIFIED_OUTPUT", "on")
    monkeypatch.setenv("VOICE_LEARNING_NOTES", "on")
    monkeypatch.setenv("VOICE_INTENT_MODE", "on")
    monkeypatch.setattr(jev_choice, "provider_settings", lambda: ("mock", "test-credential"))
    accounts.initialize()
    users = {"ordinary": "1" * 32, "new_user": "2" * 32, "mma": "3" * 32}
    with accounts.database() as db:
        db.executemany("INSERT INTO users(id, username, created_at) VALUES (?, ?, 0)",
                       [(uid, name) for name, uid in users.items()])
    return users


def test_public_main_enables_features_for_registered_users(public_accounts):
    for name, uid in public_accounts.items():
        with tenant.scope(uid):
            assert night_gap_scope.account_name() == name
            assert maintenance_rollout.enabled()
            assert omni_output.enabled() and learning_notes.enabled()
            assert coaching.enabled() and rollout.enabled()
        account = {"username": name}
        assert voice_rollout.enabled(account) and voice_intent_rollout.enabled(account)
    assert not voice_rollout.enabled(None) and not voice_intent_rollout.enabled(None)
    with tenant.scope("f" * 32):
        assert night_gap_scope.account_name() is None
        assert not omni_output.enabled() and not learning_notes.enabled()


def test_public_night_worker_starts_from_release_day_and_uses_own_storage(public_accounts, monkeypatch, tmp_path):
    uid = public_accounts["new_user"]
    monkeypatch.setenv("ENGLISHGAP_NIGHT_ACCOUNT_ID", uid)
    with tenant.scope(uid):
        assert not night_gap_job.covers("2026-11-17")
        assert night_gap_job.covers("2026-11-18")
    assert night_gap_scope.worker_settings() == (
        "new_user", tmp_path / "users" / uid, tmp_path / "night-reports" / "new_user")
    with pytest.raises(ValueError):
        night_gap_scope.account_report_root(tmp_path, "../other")


def test_public_tutor_uses_main_defaults_and_respects_saved_flags(public_accounts):
    engine = create_engine("sqlite://")
    Base.metadata.create_all(engine)
    with Session(engine) as db:
        assert all(features.feature_enabled(db, name) for name in features.FEATURES)
        features.set_feature(db, "preferences", False)
        assert not features.feature_enabled(db, "preferences")
        assert not features.feature_enabled(db, "unknown")
