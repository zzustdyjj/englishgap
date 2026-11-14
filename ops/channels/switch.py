"""Switch ONLY one developer channel to a prepared release; never restore data."""
import fcntl
import os
import subprocess
import sys
import time
import urllib.request
import urllib.error
from pathlib import Path

BASE=Path('/opt/englishgap')


def run(*args):
    return subprocess.check_output(args,text=True,stderr=subprocess.STDOUT).strip()


def switch(channel, target):
    assert channel in ('first001','mma')
    folder=BASE/'channels'/channel
    target=Path(target).resolve()
    assert target.is_relative_to(folder.resolve()) and target != folder.resolve()
    for item in ('code/app/main.py','code/.env','ops/intent.env','venv/bin/python'):
        assert (target/item).exists(), 'Incomplete prepared release'
    current=folder/'current';previous=current.resolve()
    assert previous!=target, 'Already active'
    service='englishgap-'+channel
    def point(path):
        pending=folder/'current.pending'
        if pending.is_symlink(): pending.unlink()
        pending.symlink_to(path);pending.replace(current)
    with (BASE/'release-switch.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        backup=run(str(BASE/'bin/backup.sh'))
        print('DATA_BACKUP',backup.splitlines()[0],flush=True)
        try:
            point(target);run('systemctl','restart',service)
            for attempt in range(60):
                try:
                    port=8002 if channel=='first001' else 8003
                    urllib.request.urlopen(f'http://127.0.0.1:{port}/api/version',timeout=2)
                    raise RuntimeError('Anonymous developer-channel request unexpectedly accepted')
                except urllib.error.HTTPError as e:
                    if e.code!=403: raise
                    pid=run('systemctl','show',service,'-p','MainPID','--value')
                    assert Path('/proc/'+pid+'/cwd').resolve()==target/'code'
                    break
                except OSError:
                    if attempt==59: raise
                    time.sleep(.5)
            (folder/'previous.txt').write_text(str(previous)+'\n')
            print('ACTIVE',channel,target,'PREVIOUS',previous,flush=True)
        except BaseException:
            point(previous);run('systemctl','restart',service);raise


if __name__=='__main__': switch(*sys.argv[1:])
