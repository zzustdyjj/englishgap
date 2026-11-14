"""One-time server split. Run as root from the uploaded infrastructure directory."""
import fcntl
import shutil
import subprocess
import time
import urllib.request
from pathlib import Path

BASE = Path('/opt/englishgap')
SOURCE = BASE / 'releases/20261114-inkstone'
ROOT = BASE / 'channels'
INFRA = Path(__file__).resolve().parent
OVERRIDE = Path('/etc/systemd/system/englishgap.service.d/90-release.conf')
NGINX = Path('/etc/nginx/sites-enabled/englishgap').resolve()
BACKUP = INFRA / 'before'


def run(*args):
    return subprocess.check_output(args, text=True, stderr=subprocess.STDOUT).strip()


def unit(channel, port, release):
    return f'''[Unit]
Description=EnglishGap {channel} channel
After=network.target
[Service]
User=englishgap
Group=englishgap
WorkingDirectory={release}/code
Environment=DATA_DIR={BASE}/data
Environment=ACCOUNTS_ENABLED=1
Environment=ENGLISHGAP_CHANNEL={channel}
Environment=PYTHONDONTWRITEBYTECODE=1
Environment=LITELLM_LOCAL_MODEL_COST_MAP=True
EnvironmentFile={release}/ops/intent.env
ExecStart={release}/venv/bin/python -m uvicorn runtime:app --app-dir {INFRA} --host 127.0.0.1 --port {port} --proxy-headers --forwarded-allow-ips 127.0.0.1
Restart=always
RestartSec=3
NoNewPrivileges=true
PrivateTmp=true
ProtectSystem=full
ProtectHome=true
[Install]
WantedBy=multi-user.target
'''


def rollback():
    NGINX.write_bytes((BACKUP/'nginx').read_bytes())
    OVERRIDE.write_bytes((BACKUP/'override').read_bytes())
    for name in ('first001', 'mma', 'router'):
        subprocess.run(['systemctl', 'disable', '--now', 'englishgap-'+name], capture_output=True)
    run('systemctl', 'daemon-reload')
    run('systemctl', 'restart', 'englishgap')
    run('nginx', '-t')
    run('systemctl', 'reload', 'nginx')


def install():
    assert not BACKUP.exists(), 'Already attempted: inspect before rerunning'
    assert run('systemctl','show','englishgap','-p','WorkingDirectory','--value') == str(SOURCE/'code')
    BACKUP.mkdir(mode=0o700)
    shutil.copy2(NGINX, BACKUP/'nginx'); shutil.copy2(OVERRIDE, BACKUP/'override')
    ROOT.mkdir(exist_ok=True)
    for channel, port in (('first001',8002),('mma',8003)):
        folder = ROOT/channel
        folder.mkdir(exist_ok=True)
        release = folder/'initial-20261114'
        release.mkdir()
        shutil.copytree(SOURCE/'code', release/'code', ignore=shutil.ignore_patterns('__pycache__'))
        shutil.copytree(SOURCE/'ops', release/'ops')
        (release/'venv').symlink_to(SOURCE/'venv')
        run('chown','-R','englishgap:englishgap',str(release/'code'))
        (folder/'current').symlink_to(release)
        Path('/etc/systemd/system/englishgap-'+channel+'.service').write_text(unit(channel,port,folder/'current'))
    gateway = f'''[Unit]
Description=EnglishGap authenticated channel router
After=network.target
[Service]
User=englishgap
Group=englishgap
Environment=DATA_DIR={BASE}/data
Environment=PYTHONDONTWRITEBYTECODE=1
ExecStart={SOURCE}/venv/bin/python -m uvicorn router:app --app-dir {INFRA} --host 127.0.0.1 --port 8004
Restart=always
NoNewPrivileges=true
ProtectSystem=strict
ReadWritePaths={BASE}/data
ProtectHome=true
PrivateTmp=true
[Install]
WantedBy=multi-user.target
'''
    Path('/etc/systemd/system/englishgap-router.service').write_text(gateway)
    try:
        run('systemctl','stop','englishgap')
        backup = run(str(BASE/'bin/backup.sh'))
        (BACKUP/'data-backup.txt').write_text(backup)
        print('DATA_BACKUP', backup.splitlines()[0], flush=True)
        OVERRIDE.write_text(f'''[Service]
WorkingDirectory={SOURCE}/code
Environment=ENGLISHGAP_CHANNEL=stable
ExecStart=
ExecStart={SOURCE}/venv/bin/python -m uvicorn runtime:app --app-dir {INFRA} --host 127.0.0.1 --port 8001 --proxy-headers --forwarded-allow-ips 127.0.0.1
EnvironmentFile={SOURCE}/ops/intent.env
''')
        run('systemctl','daemon-reload')
        run('systemctl','start','englishgap')
        for name in ('first001','mma','router'): run('systemctl','enable','--now','englishgap-'+name)
        for port in (8001,8002,8003,8004):
            for attempt in range(60):
                try:
                    urllib.request.urlopen(f'http://127.0.0.1:{port}/login', timeout=2).close()
                    break
                except urllib.error.HTTPError as e:
                    if port in (8002,8003) and e.code == 403: break
                    raise
                except OSError:
                    if attempt == 59: raise
                    time.sleep(.5)
        original = (BACKUP/'nginx').read_text()
        assert original.count('proxy_pass http://127.0.0.1:8001;') == 1
        route = '''location = /_englishgap_channel {
        internal;
        proxy_pass http://127.0.0.1:8004/route;
        proxy_pass_request_body off;
        proxy_set_header Content-Length "";
        proxy_set_header Cookie $http_cookie;
    }
    location / {
        auth_request /_englishgap_channel;
        auth_request_set $englishgap_upstream $upstream_http_x_channel_upstream;'''
        assert 'location / {' in original
        NGINX.write_text(original.replace('location / {',route).replace('proxy_pass http://127.0.0.1:8001;', 'proxy_pass http://$englishgap_upstream;'))
        run('nginx','-t');run('systemctl','reload','nginx')
        print('CHANNEL_SPLIT_ACTIVE',flush=True)
    except BaseException:
        rollback()
        raise


if __name__ == '__main__':
    import sys
    with (BASE/'release-switch.lock').open('a') as lock:
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        if sys.argv[1:] == ['rollback']: rollback()
        else: install()
