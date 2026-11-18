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


def enabled_for(username, preview_users):
    return bool(username and (public_main() or username in preview_users))
