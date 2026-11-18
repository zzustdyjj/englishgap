"""Authenticated, per-call opt-in. Never trusts URL or client account claims."""
import os
from . import config, release_scope

ACCOUNTS=frozenset({'first001','mma','sunny','cheng'})

def learning_allowed(message):
    # Keep unfinished developer drafts out of learning even after mode is disabled.
    if getattr(message,'kind',None)!='incomplete':return True
    from .gap_learning.rollout import enabled as developer_learning
    return not developer_learning()

def enabled(account):
    from .tutor.jev_choice import provider_settings
    return bool(config.ACCOUNTS_ENABLED and account and release_scope.enabled_for(account.get('username'), ACCOUNTS)
                and os.getenv('VOICE_INTENT_MODE','off')=='on' and provider_settings()[1])
