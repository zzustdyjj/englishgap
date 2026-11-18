"""Fail-closed feature selection from authenticated server-side tenant identity."""
import os
from .. import config, release_scope

DEVELOPERS = frozenset({'first001', 'mma', 'sunny', 'cheng'})
VERSION = 'gap-learning-v1'


def enabled() -> bool:
    if not config.ACCOUNTS_ENABLED:
        return os.environ.get('GAP_LEARNING_DEV') == '1'
    return release_scope.enabled_for(release_scope.account_username(), DEVELOPERS)
