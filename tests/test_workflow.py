import os
import shutil
import subprocess
from contextlib import chdir
from datetime import datetime, timedelta, timezone
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import httpx
import yaml
from pydantic import BaseModel, Field

from fortune.automation.notify import Payload, Receipt, notify
from fortune.automation.schedule import scheduled_periods

ROOT = Path(__file__).resolve().parents[1]


def bash_path() -> str:
    if os.name != 'nt':
        return 'bash'
    git_dir = subprocess.check_output(['git', '--exec-path'], text=True).strip()
    return str(Path(git_dir).parents[2] / 'bin/bash.exe')


class Trigger(BaseModel):
    cron: str

    def instant(self) -> datetime:
        minute, hour, *_ = self.cron.split()
        return datetime(2026, 12, 23, int(hour), int(minute), tzinfo=timezone.utc)


class Events(BaseModel):
    schedule: list[Trigger]


class Concurrency(BaseModel):
    group: str
    cancel_in_progress: bool = Field(alias='cancel-in-progress')


class WorkflowEnv(BaseModel):
    REPORT_PERIOD: str


class Workflow(BaseModel):
    on: Events
    concurrency: Concurrency
    env: WorkflowEnv


class WorkflowTests(TestCase):
    def test_cron_matches_exact_preheat_boundary(self) -> None:
        content = (ROOT / '.github/workflows/daily.yml').read_text(encoding='utf-8')
        workflow = Workflow.model_validate(yaml.load(content, Loader=yaml.BaseLoader))
        preheat, primary, _ = sorted(trigger.instant() for trigger in workflow.on.schedule)
        with TemporaryDirectory() as folder:
            archive = Path(folder)
            earlier = scheduled_periods(None, archive, now=lambda: preheat - timedelta(seconds=1),
                                        wait=lambda _: self.fail('预热之前只能补昨天'))
            self.assertEqual([p.filename for p in earlier], ['2026-12-22-daily.md'])
            clock = iter([preheat, primary])
            waits: list[float] = []
            due = scheduled_periods(None, archive, now=clock.__next__, wait=waits.append)
            self.assertEqual(waits, [(primary - preheat).total_seconds()])
            self.assertEqual([p.filename for p in due], ['2026-12-23-daily.md'])

    def test_serialized_preheat_primary_and_fallback(self) -> None:
        content = (ROOT / '.github/workflows/daily.yml').read_text(encoding='utf-8')
        workflow = Workflow.model_validate(yaml.load(content, Loader=yaml.BaseLoader))
        self.assertCountEqual([item.cron for item in workflow.on.schedule],
                              ['50 8 * * *', '0 9 * * *', '0 10 * * *'])
        self.assertEqual(workflow.concurrency.group, 'crystal-reports')
        self.assertFalse(workflow.concurrency.cancel_in_progress)
        self.assertEqual(workflow.env.REPORT_PERIOD, "${{ github.event_name == 'schedule' && 'auto' || inputs.period }}")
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
                        GITHUB_REF='refs/heads/main', DEFAULT_BRANCH='main', GITHUB_OUTPUT='output',
                        GITHUB_EVENT_NAME='schedule', REPORT_PERIOD='auto')
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.root = Path(folder.name)
        self.remote = self.root / 'remote.git'
        self.git('init', '-q', '-b', 'main')
        self.git('init', '--bare', '-q', '-b', 'main', 'remote.git')
        self.git('remote', 'add', 'origin', self.remote.as_posix())
        (self.root / 'scripts').mkdir()
        script = ROOT / 'scripts/archive.sh'
        (self.root / 'scripts/archive.sh').write_bytes(script.read_bytes().replace(b'\r\n', b'\n'))
        (self.root / 'reports').mkdir()
        (self.root / 'reports/2026-12-20-daily.md').write_text('old')
        self.git('add', 'reports', 'scripts')
        self.git('-c', 'user.name=test', '-c', 'user.email=test@example.org', 'commit', '-qm', 'initial')
        self.git('push', '-q', 'origin', 'main')
        self.main = self.git('rev-parse', 'HEAD')

    def git(self, *args: str) -> str:
        return subprocess.check_output(['git', *args], cwd=self.root, env=self.env, text=True, timeout=30).strip()

    def run_script(self, *args: str, expected: int = 0) -> None:
        result = subprocess.run([bash_path(), 'scripts/archive.sh', *args], cwd=self.root,
                                env=self.env, capture_output=True, timeout=30)
        self.assertEqual(result.returncode, expected, result.stderr)

    def checkout(self, attempt: str, *, shallow: bool = True) -> None:
        self.root = self.remote.parent / attempt
        self.root.mkdir()
        options = ['--no-local', '--depth=1'] if shallow else []
        self.git('clone', '-q', *options, str(self.remote), '.')
        if shallow:
            self.assertEqual(self.git('rev-parse', '--is-shallow-repository'), 'true')
            (self.root / 'outbox').mkdir()

    def archived(self, *args: str) -> str:
        return self.git('--git-dir', self.remote.as_posix(), *args)

    def test_report_branch_migration_and_duplicate(self) -> None:
        name = '2026-12-23-daily.md'
        for attempt in ('first', 'repeat', 'update'):
            self.checkout('generate-' + attempt, shallow=False)
            self.run_script('load')
            if attempt != 'first':
                self.assertEqual((self.root / 'reports' / name).read_text(), 'new')
            self.checkout(attempt)
            if attempt == 'update':
                self.env.update(GITHUB_EVENT_NAME='workflow_dispatch', REPORT_PERIOD='daily')
            (self.root / 'outbox' / name).write_text('updated' if attempt == 'update' else 'new')
            self.run_script('save')
            self.assertEqual((self.root / 'pending' / name).exists(), attempt == 'first')
            self.assertEqual(self.archived('rev-parse', 'main'), self.main)
            self.assertEqual(self.archived('ls-tree', '-r', '--name-only', 'reports').splitlines(),
                             ['reports/2026-12-20-daily.md', f'reports/{name}'])
            self.assertEqual((self.root / 'output').read_text().strip(),
                             'revision=' + self.archived('rev-parse', 'reports'))
            self.assertEqual(self.archived('rev-list', '--count', 'reports'), '2' if attempt == 'update' else '1')

    def test_late_automatic_artifact_only_adds_missing_periods(self) -> None:
        daily = '2026-12-21-daily.md'
        weekly = '2026-12-21-weekly.md'
        self.checkout('fallback')
        (self.root / 'outbox' / daily).write_text('18:00')
        self.run_script('save')
        self.checkout('late')
        for name in (daily, weekly):
            (self.root / 'outbox' / name).write_text('17:00')
        self.run_script('save')
        self.assertEqual(self.archived('show', f'reports:reports/{daily}'), '18:00')
        self.assertEqual(self.archived('show', f'reports:reports/{weekly}'), '17:00')
        self.assertEqual([p.name for p in (self.root / 'pending').iterdir()], [weekly])

    def test_old_workflow_without_period_only_fills_gaps(self) -> None:
        self.env['ARCHIVE_BRANCH'] = self.env.pop('DEFAULT_BRANCH')
        self.env.pop('REPORT_PERIOD')
        self.env['GITHUB_EVENT_NAME'] = 'workflow_dispatch'
        self.checkout('legacy')
        for day in ('20', '23'):
            (self.root / f'outbox/2026-12-{day}-daily.md').write_text('retry')
        self.run_script()
        self.assertEqual(self.archived('show', 'reports:reports/2026-12-20-daily.md'), 'old')
        self.assertEqual(self.archived('show', 'reports:reports/2026-12-23-daily.md'), 'retry')
        self.assertEqual([p.name for p in (self.root / 'pending').iterdir()], ['2026-12-23-daily.md'])

    def test_push_rejection_logs_only_the_reason(self) -> None:
        hook = self.remote / 'hooks/pre-receive'
        hook.write_bytes(b'#!/bin/sh\necho "GH013: protected branch private-marker" >&2\nexit 1\n')
        hook.chmod(0o755)
        self.checkout('rejected')
        (self.root / 'outbox/2026-12-23-daily.md').write_text('new')
        self.run_script('save', expected=1)
        log = (self.root / 'logs/archive.log').read_text(encoding='utf-8')
        self.assertIn('分支保护', log)
        self.assertNotIn('private-marker', log)
        self.assertFalse((self.root / 'output').exists())

    def test_dispatch_auto_notifies_once_with_first_archive_link(self) -> None:
        name = '2026-12-23-daily.md'
        report = ('# 日报\n## 一、简洁清单版\n|优先级|水晶|场景|理由|\n|---|---|---|---|\n'
                  '|1|白水晶|通勤|简洁|\n## 二、详细分析版\n')
        config = ('ai: {base_url: http://localhost, model: fixture, timeout_seconds: 1, attempts: 1}\n'
                  'push: {serverchan: true}')
        self.env['GITHUB_EVENT_NAME'] = 'workflow_dispatch'
        response = httpx.Response(200, content=Receipt(code=0).model_dump_json(),
                                  request=httpx.Request('POST', 'https://example.org'))
        with patch.object(httpx.Client, 'post', return_value=response) as post:
            for attempt in ('first', 'repeat'):
                self.checkout(attempt)
                (self.root / 'outbox' / name).write_text(report + attempt, encoding='utf-8')
                self.run_script('save')
                revision = (self.root / 'output').read_text().strip().removeprefix('revision=')
                with chdir(self.root), patch.dict(os.environ, GITHUB_ACTIONS='true', REPORT_CONFIG_YAML=config,
                                                  SERVERCHAN_SENDKEY='SCTfixture', REPORT_REVISION=revision,
                                                  GITHUB_SERVER_URL='https://example.org', GITHUB_REPOSITORY='a/b'):
                    self.assertEqual(notify(), 0)
                self.assertEqual(post.call_count, 1)
            self.assertEqual(self.archived('rev-list', '--count', 'reports'), '1')
            payload = Payload.model_validate(post.call_args.kwargs['data'])
            sha = self.archived('rev-parse', 'reports')
            self.assertIn(f'https://example.org/a/b/blob/{sha}/reports/{name}', payload.desp)
