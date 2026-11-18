"""Account-scoped rollout of changes since the 2026-11-12 production backup.

The baseline files are frozen from 25b3eb5 (production business code 9e1f608).
Only verified session identities select a cohort; this is not a client setting.
Keep the older tutor feature flags independent of this voice-only rollout.
"""
from fastapi import Request
from fastapi.responses import FileResponse
from fastapi.staticfiles import StaticFiles
from starlette.concurrency import run_in_threadpool

from . import accounts, config, release_scope

VOICE_ACCOUNTS = frozenset({'first001', 'mma', 'sunny', 'cheng'})
ASSETS = frozenset({'app.js', 'live-voice.js', 'listening.js'})


def enabled(account=None):
    # Existing single-user mock/development tests continue to exercise the new code.
    return not config.ACCOUNTS_ENABLED or bool(account and release_scope.enabled_for(account['username'], VOICE_ACCOUNTS))


def release(account=None):
    return 'voice-stability' if enabled(account) else 'backup'


class VoiceStaticFiles(StaticFiles):
    async def __call__(self, scope, receive, send):
        # get_route_path handles the root_path added by Starlette's /static mount.
        path = self.get_path(scope)
        if not config.ACCOUNTS_ENABLED or path not in ASSETS:
            return await super().__call__(scope, receive, send)
        request = Request(scope, receive)
        account = None
        if config.ACCOUNTS_ENABLED:
            account = await run_in_threadpool(accounts.current, request.cookies.get(accounts.COOKIE))
        root = config.BASE_DIR / 'static'
        if not enabled(account):
            root /= 'voice-baseline'
        # Do not allow conditional 304 or shared caches to reuse a different cohort.
        await FileResponse(root / path, headers={'Cache-Control':'no-store', 'Vary':'Cookie'})(scope, receive, send)
