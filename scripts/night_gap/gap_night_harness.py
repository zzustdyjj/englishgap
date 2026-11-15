"""Run the read-only GAP experiment with resumable on-disk checkpoints."""

import argparse
from datetime import date
import json
import os
from pathlib import Path
import re
import subprocess
import sys
import time


sys.path.insert(0, str(Path(__file__).resolve().parents[2]))
from app.night_gap_scope import worker_settings


VERSION = 'v1'


def stage_path(value, stage):
    account, _, root = worker_settings()
    path = Path(value).resolve()
    if (path.name != stage or path.parent.parent != root
            or not re.fullmatch(rf'{account}-\d{{4}}-\d{{2}}-\d{{2}}-v\d+-[a-f0-9]{{64}}', path.parent.name)):
        raise ValueError('stage directory outside the harness workspace')
    return path


def read_json(path):
    try:
        value = json.loads(path.read_text(encoding='utf-8'))
    except (OSError, ValueError):
        return {}
    return value if isinstance(value, dict) else {}


def atomic_text(path, content):
    temp = path.with_suffix(path.suffix + '.tmp')
    with temp.open('w', encoding='utf-8') as handle:
        handle.write(content)
        handle.flush()
        os.fsync(handle.fileno())
    temp.replace(path)


def run_stages(folder, snapshot, extract, review, *, pause=time.sleep, attempts=2):
    folder.mkdir(parents=True, exist_ok=True)
    state_path = folder / 'state.json'
    state = read_json(state_path)
    if state and state.get('snapshot') != snapshot:
        raise ValueError('checkpoint belongs to another snapshot')
    if not state:
        state = {'snapshot': snapshot, 'status': 'running', 'errors': [], 'calls': {'extract': 0, 'review': 0}}

    def save(status, stage):
        state.update(status=status, stage=stage)
        atomic_text(state_path, json.dumps(state, ensure_ascii=False, indent=2) + '\n')

    def extraction():
        report = read_json(folder / 'extraction' / 'report.json')
        raw = read_json(folder / 'extraction' / 'raw-final-output.json')
        return (report.get('summary', {}).get('input_sha256') == snapshot
                and report['summary'].get('ready_for_review') is True
                and isinstance(report.get('gaps'), list) and isinstance(raw.get('gaps'), list))

    def reviewed():
        info = read_json(folder / 'review' / '03-metrics.json')
        data = read_json(folder / 'review' / '02-reviewed.json')
        return (type(info.get('after')) is int and isinstance(data.get('gaps'), list)
                and info['after'] == len(data['gaps']) and (folder / 'review' / 'gap-two-step-review.md').is_file())

    def step(name, invoke, checkpoint):
        for attempt in range(attempts):
            if checkpoint():
                return True
            if state['calls'][name] >= 4:
                break
            state['calls'][name] += 1
            save('running', name)
            try:
                invoke()
                if checkpoint():
                    return True
                reason = 'missing or invalid checkpoint'
            except subprocess.TimeoutExpired:
                reason = 'worker timed out'
            except subprocess.CalledProcessError as exc:
                reason = f'worker exited {exc.returncode}'
            state['errors'].append({'stage': name, 'attempt': state['calls'][name], 'reason': reason})
            save('running', name)
            if attempt + 1 < attempts:
                pause(2 ** attempt)
        return checkpoint()

    if not step('extract', extract, extraction):
        draft = folder / 'extraction' / 'gap-extraction.md'
        extracted = read_json(folder / 'extraction' / 'report.json')
        if extracted.get('summary', {}).get('input_sha256') == snapshot and extracted.get('gaps') and draft.is_file():
            atomic_text(folder / 'report.md', '# 夜间 GAP 部分完成\n\n提取未通过完整性校验，以下为可保留的候选。\n\n'
                        + draft.read_text(encoding='utf-8'))
            save('partial', 'extract')
        else:
            atomic_text(folder / 'report.md', '# 夜间 GAP 整理失败\n\n全量提取未产出可用检查点。运行错误见同目录的 state.json。\n')
            save('failed', 'extract')
    elif not step('review', review, reviewed):
        draft = folder / 'extraction' / 'gap-extraction.md'
        text = draft.read_text(encoding='utf-8') if draft.exists() else ''
        atomic_text(folder / 'report.md', '# 夜间 GAP 部分完成\n\n已保留提取候选。校验重试用尽，候选仍待复核。\n\n' + text)
        save('partial', 'review')
    else:
        text = (folder / 'review' / 'gap-two-step-review.md').read_text(encoding='utf-8')
        atomic_text(folder / 'report.md', text)
        save('complete', 'review')
    return state


def command(day):
    scripts = Path(__file__).resolve().parent
    return [sys.executable, str(scripts / 'gap_discover_day_compact_v2.py'), '--daytime-answers', '--coverage',
           '--images', '--thinking', '--thinking-budget=2048', '--strict-schema', f'--day={day}',
           f'--prompt-file={scripts / "gap-discovery-daytime-answers-v4.txt"}']


def fingerprint(cmd):
    probe = subprocess.run(cmd + ['--fingerprint-only'], check=True, capture_output=True, text=True, timeout=60)
    line = next(line for line in reversed(probe.stdout.splitlines()) if line.startswith('snapshot '))
    snapshot, user_count = line.split()[1:]
    if not re.fullmatch(r'[a-f0-9]{64}', snapshot):
        raise ValueError('invalid snapshot fingerprint')
    return snapshot, int(user_count)


def main():
    import fcntl

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--day', required=True, type=date.fromisoformat)
    args = parser.parse_args()
    os.umask(0o077)
    day = args.day.isoformat()
    account, _, root = worker_settings()
    cmd = command(day)
    snapshot, user_count = fingerprint(cmd)
    folder = root / f'{account}-{day}-{VERSION}-{snapshot}'
    folder.mkdir(parents=True, exist_ok=True)

    def worker(step, flags, timeout):
        print(f'{day} {step}', flush=True)
        with (folder / f'{step}.log').open('ab') as log:
            subprocess.run(cmd + [f'--expected-snapshot={snapshot}', *flags], stdout=log, stderr=log,
                           check=True, timeout=timeout)

    with (folder / 'run.lock').open('a+b') as lock:
        fcntl.flock(lock, fcntl.LOCK_EX)
        if not user_count:
            state = {'snapshot': snapshot, 'status': 'complete', 'stage': 'empty', 'errors': [], 'calls': {}}
            atomic_text(folder / 'report.md', f'# {day} 夜间 GAP\n\n当天没有用户消息。\n')
            atomic_text(folder / 'state.json', json.dumps(state, ensure_ascii=False) + '\n')
        else:
            state = run_stages(folder, snapshot,
                               lambda: worker('extract', [f'--extraction-dir={folder / "extraction"}'], 240),
                               lambda: worker('review', [f'--review-cache={folder / "extraction"}',
                                                         f'--review-output={folder / "review"}'], 210))
    print(json.dumps({'day': day, **state, 'path': str(folder)}, ensure_ascii=False), flush=True)
    return {'complete': 0, 'partial': 2, 'failed': 1}[state['status']]


if __name__ == '__main__':
    raise SystemExit(main())
