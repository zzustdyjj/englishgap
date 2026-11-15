"""Verify first001 nightly reports and import them on the server, preferably previewing first."""

import argparse
from concurrent.futures import ThreadPoolExecutor
import json
import os
from pathlib import Path
import sqlite3
import sys
from tempfile import TemporaryDirectory

from sqlalchemy import create_engine, text
from sqlalchemy.orm import Session

from gap_night_harness import VERSION, command, fingerprint

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app import config, daily, tenant
from app.gap_card_import import GapAgentDay, read_completed, save_day
from app.models import GapCard


def verify_reports(root):
    with sqlite3.connect((config.STORAGE_ROOT / 'app.db').resolve().as_uri() + '?mode=ro', uri=True) as db:
        days = [row[0] for row in db.execute("""
            SELECT DISTINCT date(datetime(created_at, '-4 hours')) FROM messages
            WHERE role = 'user' AND deleted_at IS NULL ORDER BY 1
        """)]
    def locate(day):
        snapshot, _ = fingerprint(command(day))
        return read_completed(root, root / f'first001-{day}-{VERSION}-{snapshot}')

    with ThreadPoolExecutor(max_workers=4) as pool:
        return list(pool.map(locate, days))


def load(db_path, reports, apply):
    engine = create_engine(f'sqlite:///{db_path}', connect_args={'timeout': 30})
    try:
        with tenant.scope('owner'), Session(engine) as db:
            db.connection().exec_driver_sql('BEGIN IMMEDIATE')
            for table in (GapCard.__table__, GapAgentDay.__table__):
                table.create(db.connection(), checkfirst=True)
            before = {r[0]: tuple(r) for r in db.execute(text('SELECT * FROM gaps'))}
            days = {day: save_day(db, day, snapshot, cards) for day, snapshot, cards in reports}
            current_day = daily.day_key()
            if current_day in days:
                pending = db.get(GapAgentDay, current_day)
                pending.stats = {**pending.stats, 'imported_while_open': True}
            after = {r[0]: tuple(r) for r in db.execute(text('SELECT * FROM gaps'))}
            if any(after.get(key) != value for key, value in before.items()):
                raise RuntimeError('Existing GAP reviews changed during import')
            if any(d['invalid'] for d in days.values()):
                raise RuntimeError('Invalid source or quote in reports: ' + str({day: d['invalid'] for day, d in days.items() if d['invalid']}))
            db.commit()
            return {'mode': 'applied' if apply else 'preview', 'days': days, 'before': len(before),
                    'after': len(after), 'cards_with_refs': db.execute(text('SELECT count(*) FROM gap_cards')).scalar_one()}
    finally:
        engine.dispose()


def backup(source, target):
    with sqlite3.connect(source.resolve().as_uri() + '?mode=ro', uri=True) as reader:
        with sqlite3.connect(target) as writer:
            reader.backup(writer)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--report-root', type=Path, required=True)
    parser.add_argument('--backup', type=Path)
    args = parser.parse_args()
    if (os.environ.get('ENGLISHGAP_CHANNEL') != 'first001' or not config.ACCOUNTS_ENABLED
            or os.environ.get('ENGLISHGAP_NIGHT_ACCOUNT_ID', 'owner') != 'owner'):
        raise SystemExit('First001 server channel required')
    os.umask(0o077)
    with sqlite3.connect((config.STORAGE_ROOT / 'accounts.sqlite3').resolve().as_uri() + '?mode=ro', uri=True) as db:
        if db.execute("SELECT username FROM users WHERE id='owner'").fetchone() != ('first001',):
            raise SystemExit('First001 account was not verified')
    source = config.STORAGE_ROOT / 'app.db'
    reports = verify_reports(args.report_root.resolve())
    if args.backup:
        args.backup.touch(mode=0o600, exist_ok=False)
        backup(source, args.backup)
        print(json.dumps(load(source, reports, apply=True)), flush=True)
    else:
        with TemporaryDirectory(prefix='first001-gap-preview-') as work:
            clone = Path(work) / 'app.db'
            backup(source, clone)
            print(json.dumps(load(clone, reports, apply=False)), flush=True)


if __name__ == '__main__':
    main()
