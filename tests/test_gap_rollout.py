"""Account gating cannot be enabled by client flags or local test switches."""
import importlib.util
from contextlib import contextmanager
import sqlite3

from test_flow import client
from app import accounts, config, tenant


def module():
    assert importlib.util.find_spec('app.gap_learning'), 'GAP learning package is not implemented'
    from app.gap_learning import rollout
    return rollout


def test_developer_accounts_only(monkeypatch):
    rollout = module()
    monkeypatch.setattr(config, 'ACCOUNTS_ENABLED', True)
    db = sqlite3.connect(':memory:')
    db.row_factory = sqlite3.Row
    db.execute('create table users(id text, username text)')
    names = ['first001', 'mma', 'sunny', 'ordinary', 'new_user']
    identities = [f'{i:032x}' for i in range(1, 6)]
    db.executemany('insert into users values (?,?)', zip(identities, names))
    @contextmanager
    def database():
        yield db
    monkeypatch.setattr(accounts, 'database', database)
    monkeypatch.setenv('GAP_LEARNING_DEV', '1')
    for i, identity in enumerate(identities):
        with tenant.scope(identity):
            assert rollout.enabled() is (i < 3)
    db.close()


def test_missing_identity_denied(monkeypatch):
    rollout = module()
    monkeypatch.setattr(config, 'ACCOUNTS_ENABLED', True)
    monkeypatch.setenv('GAP_LEARNING_DEV', '1')
    token = tenant._owner.set(None)
    try:
        assert not rollout.enabled()
    finally:
        tenant._owner.reset(token)


def test_local_switch_explicit_and_default_off(monkeypatch):
    rollout = module()
    monkeypatch.setattr(config, 'ACCOUNTS_ENABLED', False)
    monkeypatch.delenv('GAP_LEARNING_DEV', raising=False)
    assert not rollout.enabled()
    monkeypatch.setenv('GAP_LEARNING_DEV', '1')
    assert rollout.enabled()
