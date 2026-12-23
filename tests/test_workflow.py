import os
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

import yaml
from pydantic import BaseModel, Field

ROOT = Path(__file__).resolve().parents[1]


def bash_path() -> str:
    if os.name != 'nt':
        return 'bash'
    git_dir = subprocess.check_output(['git', '--exec-path'], text=True).strip()
    return str(Path(git_dir).parents[2] / 'bin/bash.exe')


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
        self.assertIn('options: [daily, weekly, monthly, auto]', content)
        self.assertIn('fetch-depth: 0', content)
        self.assertLess(content.index('bash scripts/archive.sh load'), content.index('bash scripts/daily.sh'))
        self.assertLess(content.index('bash scripts/archive.sh save'), content.index('bash scripts/notify.sh'))

    def test_scheduled_script_reaches_config_validation_for_missing_report(self) -> None:
        # 在独立工作区运行真正的定时脚本。空 schedule 必须被拒绝，不能启动子任务。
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
            result = subprocess.run([bash_path(), 'scripts/daily.sh'], cwd=root, env=env, timeout=120,
                                    capture_output=True, encoding='utf-8', errors='replace')
            self.assertEqual(result.returncode, 2, result.stderr)
            self.assertFalse((root / 'outbox').exists())


class ArchiveTests(TestCase):
    def setUp(self) -> None:
        self.env = os.environ.copy()
        self.env.update(GIT_CONFIG_COUNT='0', GIT_CONFIG_GLOBAL=os.devnull, GIT_CONFIG_NOSYSTEM='1',
                        GITHUB_REF='refs/heads/main', DEFAULT_BRANCH='main', GITHUB_OUTPUT='output')

    def git(self, *args: str) -> str:
        return subprocess.check_output(['git', *args], cwd=self.root, env=self.env, text=True, timeout=30).strip()

    def run_script(self, mode: str) -> None:
        result = subprocess.run([bash_path(), 'scripts/archive.sh', mode], cwd=self.root,
                                env=self.env, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, 0, result.stderr)

    def test_report_branch_migration_and_duplicate(self) -> None:
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.git('init', '-q', '-b', 'main')
        self.git('init', '--bare', '-q', '-b', 'main', 'remote.git')
        self.git('remote', 'add', 'origin', (self.root / 'remote.git').as_posix())
        (self.root / 'scripts').mkdir()
        script = ROOT / 'scripts/archive.sh'
        (self.root / 'scripts/archive.sh').write_bytes(script.read_bytes().replace(b'\r\n', b'\n'))
        (self.root / 'reports').mkdir()
        (self.root / 'reports/2026-12-20-daily.md').write_text('old')
        self.git('add', 'reports', 'scripts')
        self.git('-c', 'user.name=test', '-c', 'user.email=test@example.org', 'commit', '-qm', 'initial')
        self.git('push', '-q', 'origin', 'main')
        main = self.git('rev-parse', 'HEAD')
        remote = self.root / 'remote.git'
        name = '2026-12-23-daily.md'
        for attempt in ('first', 'repeat', 'update'):
            self.root = remote.parent / attempt
            self.root.mkdir()
            self.git('clone', '-q', str(remote), '.')
            self.run_script('load')
            if attempt != 'first':
                self.assertEqual((self.root / 'reports' / name).read_text(), 'new')
            (self.root / 'outbox').mkdir()
            (self.root / 'outbox' / name).write_text('updated' if attempt == 'update' else 'new')
            self.run_script('save')
            self.assertEqual((self.root / 'pending' / name).exists(), attempt == 'first')
            self.assertEqual(self.git('ls-remote', 'origin', 'refs/heads/main').split()[0], main)
            self.assertEqual(self.git('ls-tree', '-r', '--name-only', 'origin/reports').splitlines(),
                             ['reports/2026-12-20-daily.md', f'reports/{name}'])
            self.assertEqual((self.root / 'output').read_text().strip(),
                             'revision=' + self.git('rev-parse', 'origin/reports'))
            self.assertEqual(self.git('rev-list', '--count', 'origin/reports'), '2' if attempt == 'update' else '1')
