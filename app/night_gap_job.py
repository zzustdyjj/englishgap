"""Account-scoped nightly GAP discovery and admission into the live library."""

import json
import logging
import os
import subprocess
import sys
import time
from datetime import date, timedelta

from sqlalchemy import select

from . import accounts, config, daily, gap_episode_import, release_scope, tenant
from .db import SessionLocal
from .gap_card_import import GapAgentDay, import_completed, window
from .models import Message
from .night_gap_scope import account_name, account_report_root, worker_channel_enabled


log = logging.getLogger(__name__)


def _available():
    return worker_channel_enabled() and bool(os.getenv('ENGLISHGAP_NIGHT_REPORT_ROOT'))


def _start_date():
    if not _available():
        return None
    name = account_name()
    if name == 'first001':
        return date.min.isoformat()
    if name == 'cheng' and (day := os.getenv('ENGLISHGAP_NIGHT_CHENG_FROM')):
        return date.fromisoformat(day).isoformat()
    if name and release_scope.public_main() and (day := os.getenv('ENGLISHGAP_NIGHT_PUBLIC_FROM')):
        return date.fromisoformat(day).isoformat()
    return None


def enabled():
    return _start_date() is not None


def covers(day):
    start = _start_date()
    return start is not None and day >= start


def admitted(db, day):
    receipt = db.get(GapAgentDay, day)
    return receipt is not None and not receipt.stats.get('imported_while_open')


def run_day(day):
    if not covers(day):
        return
    start, end = window(day)
    with SessionLocal() as db:
        if admitted(db, day):
            return
        eligible = db.scalar(select(Message.id).where(Message.role == 'user', Message.deleted_at.is_(None),
                                                       Message.created_at >= start, Message.created_at < end).limit(1))
        if eligible is None:
            return
    env = {**os.environ, 'ENGLISHGAP_NIGHT_ACCOUNT_ID': tenant.owner()}
    if os.getenv('ENGLISHGAP_NIGHT_PIPELINE', 'v3') == 'v3':
        return _run_episodes(day, env)
    program = config.BASE_DIR / 'scripts' / 'night_gap' / 'gap_night_harness.py'
    result = subprocess.run([sys.executable, str(program), f'--day={day}'], capture_output=True,
                            encoding='utf-8', timeout=990, env=env)
    if result.returncode:
        raise RuntimeError(f'night GAP worker exited {result.returncode}')
    outcome = json.loads(result.stdout.splitlines()[-1])
    if outcome['day'] != day or outcome['status'] != 'complete':
        raise RuntimeError('night GAP worker returned an incomplete result')
    if outcome.get('stage') == 'empty':
        return
    with SessionLocal() as db:
        db.connection().exec_driver_sql('BEGIN IMMEDIATE')
        root = account_report_root(os.environ['ENGLISHGAP_NIGHT_REPORT_ROOT'], account_name())
        stats = import_completed(db, root, outcome['path'], outcome['snapshot'])
        if stats['invalid']:
            raise ValueError('night GAP report includes changed or invalid source material')
        receipt = db.get(GapAgentDay, day)
        if receipt.stats.get('imported_while_open'):
            receipt.stats = {key: val for key, val in receipt.stats.items() if key != 'imported_while_open'}
        db.commit()
    log.info('Night GAP %s day %s imported: %s', account_name(), day, stats)


def _run_episodes(day, env):
    """v3: one model pass splits the day into episodes and writes cards on the GAP tree."""
    folder = account_report_root(os.environ['ENGLISHGAP_NIGHT_REPORT_ROOT'], account_name()) / 'episodes'
    folder.mkdir(parents=True, exist_ok=True)
    out = folder / f'{day}.json'
    program = config.BASE_DIR / 'scripts' / 'night_gap' / 'gap_episodes.py'
    result = subprocess.run([sys.executable, str(program), f'--day={day}', f'--out={out}'], capture_output=True,
                            encoding='utf-8', timeout=900, env=env)
    if result.returncode:
        log.warning('Night GAP v3 %s day %s worker stderr: %s', account_name(), day, result.stderr[-800:])
        raise RuntimeError(f'night GAP v3 worker exited {result.returncode}')
    report = json.loads(out.read_text(encoding='utf-8'))
    if report['day'] != day or report['status'] not in ('complete', 'empty'):
        raise RuntimeError('night GAP v3 worker returned an incomplete result')
    with SessionLocal() as db:
        db.connection().exec_driver_sql('BEGIN IMMEDIATE')
        stats = gap_episode_import.save_report(db, report)
        db.commit()
    log.info('Night GAP v3 %s day %s imported: %s', account_name(), day, stats)


def start():
    if not _available():
        return

    def process_recent(name):
        start_day = _start_date()
        if start_day is None:
            return
        today = date.fromisoformat(daily.day_key())
        for ago in range(7, 0, -1):
            day = (today - timedelta(days=ago)).isoformat()
            if day < start_day:
                continue
            try:
                run_day(day)
            except Exception as exc:
                log.warning('Night GAP %s day %s failed: %s', name, day, type(exc).__name__)

    def loop(name):
        while True:
            process_recent(name)
            time.sleep(3600)

    if release_scope.public_main():
        def process_channel():
            while True:
                try:
                    for identity in accounts.account_ids():
                        with tenant.scope(identity):
                            process_recent(account_name())
                except Exception as exc:
                    log.warning('Night GAP channel scan failed: %s', type(exc).__name__)
                time.sleep(3600)

        tenant.Thread(target=process_channel, daemon=True, name='night-gap-channel').start()
        return

    for identity in accounts.account_ids():
        with tenant.scope(identity):
            if enabled():
                name = account_name()
                tenant.Thread(target=loop, args=(name,), daemon=True, name=f'night-gap-{name}').start()
