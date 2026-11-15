"""Account-scoped nightly GAP discovery and admission into the live library."""

import json
import logging
import os
from pathlib import Path
import subprocess
import sys
import time
from datetime import date, timedelta

from sqlalchemy import select

from . import config, daily, tenant
from .db import SessionLocal
from .gap_card_import import GapAgentDay, import_completed, window
from .models import Message


log = logging.getLogger(__name__)


def enabled():
    return (config.ACCOUNTS_ENABLED and os.getenv('ENGLISHGAP_CHANNEL') == 'first001'
            and bool(os.getenv('ENGLISHGAP_NIGHT_REPORT_ROOT')) and tenant.owner() == 'owner')


def admitted(db, day):
    receipt = db.get(GapAgentDay, day)
    return receipt is not None and not receipt.stats.get('imported_while_open')


def run_day(day):
    start, end = window(day)
    with SessionLocal() as db:
        if admitted(db, day):
            return
        eligible = db.scalar(select(Message.id).where(Message.role == 'user', Message.deleted_at.is_(None),
                                                       Message.created_at >= start, Message.created_at < end).limit(1))
        if eligible is None:
            return
    program = config.BASE_DIR / 'scripts' / 'night_gap' / 'gap_night_harness.py'
    result = subprocess.run([sys.executable, str(program), f'--day={day}'], capture_output=True,
                            encoding='utf-8', timeout=990)
    if result.returncode:
        raise RuntimeError(f'night GAP worker exited {result.returncode}')
    outcome = json.loads(result.stdout.splitlines()[-1])
    if outcome['day'] != day or outcome['status'] != 'complete':
        raise RuntimeError('night GAP worker returned an incomplete result')
    if outcome.get('stage') == 'empty':
        return
    with SessionLocal() as db:
        db.connection().exec_driver_sql('BEGIN IMMEDIATE')
        stats = import_completed(db, Path(os.environ['ENGLISHGAP_NIGHT_REPORT_ROOT']), outcome['path'], outcome['snapshot'])
        if stats['invalid']:
            raise ValueError('night GAP report includes changed or invalid source material')
        receipt = db.get(GapAgentDay, day)
        if receipt.stats.get('imported_while_open'):
            receipt.stats = {key: val for key, val in receipt.stats.items() if key != 'imported_while_open'}
        db.commit()
    log.info('Night GAP day %s imported: %s', day, stats)


def start():
    if not config.ACCOUNTS_ENABLED or not os.getenv('ENGLISHGAP_NIGHT_REPORT_ROOT'):
        return
    with tenant.scope('owner'):
        if not enabled():
            return

        def loop():
            while True:
                today = date.fromisoformat(daily.day_key())
                for ago in range(7, 0, -1):
                    day = (today - timedelta(days=ago)).isoformat()
                    try:
                        run_day(day)
                    except Exception as exc:
                        log.warning('Night GAP day %s failed: %s', day, type(exc).__name__)
                time.sleep(3600)

        tenant.Thread(target=loop, daemon=True, name='night-gap-owner').start()
