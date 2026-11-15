"""Resolve the main development accounts and their private night GAP storage."""

import os
from pathlib import Path

from . import accounts, config, tenant


def account_name():
    identity = tenant.owner()
    if identity == 'owner':
        return 'first001'
    if config.ACCOUNTS_ENABLED:
        with accounts.database() as db:
            row = db.execute("SELECT 1 FROM users WHERE id=? AND username='cheng'", (identity,)).fetchone()
        if row:
            return 'cheng'
    return None


def account_report_root(base, name):
    if name not in ('first001', 'cheng'):
        raise ValueError('night GAP account is outside the main development group')
    base = Path(base).resolve()
    root = base if name == 'first001' else base / name
    if root.resolve() != root:
        raise ValueError('night GAP report root must not be shared across accounts')
    return root


def worker_settings():
    if os.getenv('ENGLISHGAP_CHANNEL') != 'first001' or not config.ACCOUNTS_ENABLED:
        raise ValueError('night GAP worker requires the main development channel')
    with tenant.scope(os.getenv('ENGLISHGAP_NIGHT_ACCOUNT_ID') or 'owner'):
        name = account_name()
        if name is None:
            raise ValueError('night GAP account is outside the main development group')
        data = tenant.data_dir().absolute()
        if data.resolve() != data or any((data / entry).is_symlink() for entry in ('app.db', 'uploads')):
            raise ValueError('night GAP data path must not be shared across accounts')
        base = os.getenv('ENGLISHGAP_NIGHT_REPORT_ROOT', '/opt/englishgap/reports/gap-night-harness')
        return name, data, account_report_root(base, name)
