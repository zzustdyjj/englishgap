"""Fail-closed feature selection from authenticated server-side tenant identity."""
import os
from .. import accounts, config, tenant

DEVELOPERS = frozenset({'first001', 'mma', 'sunny', 'cheng'})
VERSION = 'gap-learning-v1'


def enabled() -> bool:
    if not config.ACCOUNTS_ENABLED:
        return os.environ.get('GAP_LEARNING_DEV') == '1'
    try:
        identity = tenant.owner()
    except RuntimeError:
        return False
    with accounts.database() as db:
        row = db.execute('SELECT username FROM users WHERE id=?', (identity,)).fetchone()
    return bool(row and row['username'] in DEVELOPERS)
