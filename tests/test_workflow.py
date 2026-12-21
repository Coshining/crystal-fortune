import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import yaml
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]


class Trigger(BaseModel):
    cron: str


class Events(BaseModel):
    schedule: list[Trigger]


class Concurrency(BaseModel):
    group: str
    cancel_in_progress: bool = Field(alias='cancel-in-progress')


class Workflow(BaseModel):
    on: Events
    concurrency: Concurrency


class WorkflowTests(TestCase):
    def test_serialized_preheat_primary_and_fallback(self) -> None:
        content = (ROOT / '.github/workflows/daily.yml').read_text(encoding='utf-8')
        workflow = Workflow.model_validate(yaml.load(content, Loader=yaml.BaseLoader))
        self.assertCountEqual([item.cron for item in workflow.on.schedule],
                              ['50 8 * * *', '0 9 * * *', '0 10 * * *'])
        self.assertEqual(workflow.concurrency.group, 'crystal-reports')
        self.assertFalse(workflow.concurrency.cancel_in_progress)
        self.assertIn("${{ github.event_name == 'schedule' && 'auto' || inputs.period }}", content)
        self.assertNotIn('github.event.schedule ==', content)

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
            script = ROOT / 'scripts/daily.sh'
            (root / 'scripts/daily.sh').write_bytes(script.read_bytes().replace(b'\r\n', b'\n'))
            shutil.copy(ROOT / 'requirements.txt', root)
            shutil.copytree(ROOT / 'fortune', root / 'fortune', ignore=shutil.ignore_patterns('__pycache__'))
            env = os.environ.copy()
            env.update(GITHUB_ACTIONS='true', GITHUB_EVENT_NAME='schedule', REPORT_PERIOD='auto',
                       REPORT_DATE='', PYTHONUTF8='1',
                       REPORT_CONFIG_YAML='ai: {base_url: https://example.org, model: test, '
                                          'timeout_seconds: 1, attempts: 1}\nschedule: {}')
            result = subprocess.run([bash, 'scripts/daily.sh'], cwd=root, env=env, timeout=45,
                                    capture_output=True, encoding='utf-8', errors='replace')
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertFalse((root / 'outbox').exists())
