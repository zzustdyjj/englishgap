"""Resolve eligible accounts and their private night GAP storage."""

import os
from pathlib import Path
import re

from . import config, release_scope, tenant

PREVIEW_ACCOUNTS = frozenset({'first001', 'cheng'})


def worker_channel_enabled():
    channel = os.getenv('ENGLISHGAP_CHANNEL')
    return config.ACCOUNTS_ENABLED and (
        channel == 'first001' or (release_scope.public_main() and channel in {'stable', 'mma'}))


def account_name():
    if not config.ACCOUNTS_ENABLED and tenant.owner() == 'owner':
        return 'first001'
    name = release_scope.account_username()
    return name if release_scope.enabled_for(name, PREVIEW_ACCOUNTS) else None


def account_report_root(base, name):
    if not name or not re.fullmatch(r'[a-z0-9_]{3,32}', name) or not release_scope.enabled_for(name, PREVIEW_ACCOUNTS):
        raise ValueError('night GAP account is outside the release scope')
    base = Path(base).resolve()
    root = base if name == 'first001' else base / name
    if root.resolve() != root:
        raise ValueError('night GAP report root must not be shared across accounts')
    return root


def worker_settings():
    if not worker_channel_enabled():
        raise ValueError('night GAP worker requires an enabled release channel')
    with tenant.scope(os.getenv('ENGLISHGAP_NIGHT_ACCOUNT_ID') or 'owner'):
        name = account_name()
        if name is None:
            raise ValueError('night GAP account is outside the release scope')
        data = tenant.data_dir().absolute()
        if data.resolve() != data or any((data / entry).is_symlink() for entry in ('app.db', 'uploads')):
            raise ValueError('night GAP data path must not be shared across accounts')
        base = os.getenv('ENGLISHGAP_NIGHT_REPORT_ROOT', '/opt/englishgap/reports/gap-night-harness')
        return name, data, account_report_root(base, name)
