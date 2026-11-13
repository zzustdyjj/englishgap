"""本地离线检查入口；使用 mock 和临时数据，失败时返回非零状态。

python scripts/check.py
python scripts/check.py --only node syntax
界面/手机检查另见 scripts/ui_checks/README.md，不自动操作真机。
"""
import argparse
import os
from pathlib import Path
import subprocess
import sys
import tempfile

ROOT = Path(__file__).resolve().parents[1]
SUITES = ('pytest', 'node', 'syntax', 'accounts', 'cache')


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('--only', nargs='+', choices=SUITES, default=list(SUITES))
    args = parser.parse_args()
    with tempfile.TemporaryDirectory(prefix='saturn-check-') as data:
        env = {**os.environ, 'PYTHONPATH': str(ROOT), 'PYTHONIOENCODING': 'utf-8',
               'DATA_DIR': data, 'ACCOUNTS_ENABLED': '0', 'ACCESS_PASSWORD': '',
               'LLM_MODEL': 'mock', 'VOICE_MODEL': 'mock', 'TTS_PROVIDER': 'browser',
               'NIGHTLY_ORGANIZE': 'off', 'LLM_EXTRA_BODY': ''}
        for suite in args.only:
            if suite == 'pytest':
                commands = [[sys.executable, '-m', 'pytest', '-q']]
            elif suite == 'node':
                commands = [['node', str(p)] for p in sorted((ROOT / 'tests').glob('*.cjs'))]
            elif suite == 'syntax':
                commands = [['node', '--input-type=module', '--check', str(p)] for p in sorted((ROOT / 'static').rglob('*.js'))
                            if 'vendor' not in p.relative_to(ROOT / 'static').parts]
            elif suite == 'accounts':
                commands = [[sys.executable, str(ROOT / 'tests' / filename)] for filename in (
                    'accounts_check.py', 'accounts_maintenance_check.py',
                    'accounts_coaching_check.py', 'accounts_gap_learning_check.py',
                    'accounts_voice_rollout_check.py')]
            else:
                commands = [[sys.executable, str(ROOT / 'tests' / 'static_cache_check.py')]]
            print(f'\n检查 {suite}', flush=True)
            for command in commands:
                # 浏览器同时有经典脚本和 ES module；stdin 模块语法检查不加载 URL 依赖。
                source = Path(command.pop()) if suite == 'syntax' else None
                result = subprocess.run(command, cwd=ROOT, env=env,
                                        input=source.read_bytes() if source else None)
                if result.returncode:
                    if source:
                        print(f'语法失败：{source}', flush=True)
                    return result.returncode
        print('\n所选检查全部通过', flush=True)
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
