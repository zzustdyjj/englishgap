"""Back up the account registry, each learning DB, and uploads without importing the app.

For a fully consistent release snapshot stop englishgap first; online runs use SQLite's
backup API for each database. Keep the destination private: it includes session hashes
and, before owner activation, the activation secret.
"""
import argparse
import json
import os
import sqlite3
import tarfile
from datetime import datetime
from pathlib import Path


def backup(data: Path, destination: Path):
    data, destination = data.resolve(), destination.resolve()
    destination.mkdir(parents=True, exist_ok=False, mode=0o700)
    inventory = {}

    def database(source, target):
        target.parent.mkdir(parents=True, exist_ok=True)
        with sqlite3.connect(f'{source.as_uri()}?mode=ro', uri=True) as src, sqlite3.connect(target) as out:
            src.backup(out)
            assert out.execute('PRAGMA integrity_check').fetchone()[0] == 'ok'
            inventory[str(source.relative_to(data))] = {
                row[0]: out.execute('SELECT COUNT(*) FROM "'+row[0].replace('"','""')+'"').fetchone()[0]
                for row in out.execute("SELECT name FROM sqlite_master WHERE type='table'")}
        target.chmod(0o600)

    stores = [data]
    if (data/'accounts.sqlite3').exists():
        database(data/'accounts.sqlite3', destination/'accounts.sqlite3')
        with sqlite3.connect(destination/'accounts.sqlite3') as db:
            stores += [data/'users'/uid for (uid,) in db.execute("SELECT id FROM users WHERE id != 'owner'")]
    for root in stores:
        if (root/'app.db').exists():
            database(root/'app.db', destination/(root/'app.db').relative_to(data))
        elif root != data:
            raise RuntimeError('Account learning database missing')
    files, total = 0, 0
    with tarfile.open(destination/'files.tar.gz', 'w:gz') as archive:
        for root in stores:
            uploads = root/'uploads'
            if uploads.exists():
                archive.add(uploads, arcname=str(uploads.relative_to(data)))
                for file in uploads.rglob('*'):
                    if file.is_file():
                        files += 1
                        total += file.stat().st_size
        activation = data/'first001-activation.txt'
        if activation.exists():
            archive.add(activation, arcname=activation.name)
    (destination/'files.tar.gz').chmod(0o600)
    inventory['uploads'] = {'files':files, 'bytes':total}
    (destination/'inventory.json').write_text(json.dumps(inventory, indent=2), encoding='utf-8')
    return inventory


if __name__ == '__main__':
    parser = argparse.ArgumentParser()
    parser.add_argument('--data', type=Path, required=True)
    parser.add_argument('--backups', type=Path, required=True)
    args = parser.parse_args()
    os.umask(0o077)
    dest = args.backups/('accounts-'+datetime.now().strftime('%Y%m%d-%H%M%S-%f'))
    result = backup(args.data, dest)
    print(dest)
    print(json.dumps(result, ensure_ascii=False))
