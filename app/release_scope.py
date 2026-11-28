"""Select the public main release from server configuration and account context."""

import os

from . import accounts, config, tenant


def public_main():
    return os.getenv("ENGLISHGAP_PUBLIC_MAIN") == "1"


def account_username():
    if not config.ACCOUNTS_ENABLED:
        return None
    try:
        identity = tenant.owner()
    except RuntimeError:
        return None
    with accounts.database() as db:
        row = db.execute("SELECT username FROM users WHERE id=?", (identity,)).fetchone()
    return row["username"] if row else None


def enabled_for(username):
    """所有登录用户用同一套功能，没有按账号名单开放的东西。"""
    return bool(username)
