import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

ROOT = Path(__file__).resolve().parents[1]


class WorkflowTests(TestCase):
    def test_scheduled_script_reaches_config_validation_for_missing_report(self) -> None:
        # 在独立工作区运行真正的定时脚本。空 schedule 必须被拒绝，不能启动子任务。
        bash = 'bash'
        if os.name == 'nt':
            git_dir = subprocess.check_output(['git', '--exec-path'], text=True).strip()
            bash = str(Path(git_dir).parents[2] / 'bin/bash.exe')
        with TemporaryDirectory() as folder:
            root = Path(folder)
            (root / 'reports').mkdir()
            (root / 'scripts').mkdir()
            for script in (ROOT / 'scripts').glob('daily.sh'):
                (root / 'scripts' / script.name).write_bytes(script.read_bytes().replace(b'\r\n', b'\n'))
            for script in (ROOT / 'scripts').glob('*.py'):
                shutil.copy(script, root / 'scripts')
            shutil.copy(ROOT / 'requirements.txt', root)
            shutil.copytree(ROOT / 'fortune', root / 'fortune', ignore=shutil.ignore_patterns('__pycache__'))
            env = os.environ.copy()
            env.update(GITHUB_ACTIONS='true', GITHUB_EVENT_NAME='schedule', REPORT_PERIOD='auto',
                       REPORT_DATE='', SETTLE_SCHEDULE='true', SCHEDULE_DEADLINE='',
                       REPORT_CONFIG_YAML='ai: {base_url: https://example.org, model: test, '
                                          'timeout_seconds: 1, attempts: 1}\nschedule: {}')
            result = subprocess.run([bash, 'scripts/daily.sh'], cwd=root, env=env, timeout=45,
                                    capture_output=True, encoding='utf-8', errors='replace')
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertFalse((root / 'outbox').exists())
