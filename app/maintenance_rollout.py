"""Scope maintenance fixes to the selected release."""
from . import config, release_scope


def enabled():
    if not config.ACCOUNTS_ENABLED:
        return True
    return release_scope.enabled_for(release_scope.account_username())
