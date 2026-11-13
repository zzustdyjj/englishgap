"""Recovered maintenance fixes use authenticated developer accounts only."""
from . import accounts, config, tenant
from .voice_rollout import VOICE_ACCOUNTS


def enabled():
    if not config.ACCOUNTS_ENABLED:
        return True
    with accounts.database() as db:
        row = db.execute('SELECT username FROM users WHERE id=?', (tenant.owner(),)).fetchone()
    return bool(row and row['username'] in VOICE_ACCOUNTS)
