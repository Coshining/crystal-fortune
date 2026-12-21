from __future__ import annotations

import re
import subprocess
import sys
import time
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo


ROOT = Path(__file__).resolve().parent.parent
BEIJING = ZoneInfo('Asia/Shanghai')
REPORT = re.compile(r'^\d{4}-\d{2}-\d{2}-(daily|weekly|monthly)\.md$')


def expected_reports(day: str) -> list[str]:
    import yaml
    import os

    content = os.getenv('REPORT_CONFIG_YAML') or (ROOT / 'config.yaml').read_text(encoding='utf-8')
    settings = yaml.safe_load(content)
    schedule = settings.get('schedule') or {}
    if schedule and schedule.get('timezone') != 'Asia/Shanghai':
        raise ValueError('自动调度要求 schedule.timezone 为 Asia/Shanghai。')
    daily = schedule.get('daily', True)
    weekly = schedule.get('weekly', False)
    monthly = schedule.get('monthly', False)
    current = datetime.strptime(day, '%Y-%m-%d').date()
    result = []
    if daily:
        result.append(f'{current}-daily.md')
    if weekly and current.weekday() == 0:
        result.append(f'{current - timedelta(days=current.weekday())}-weekly.md')
    if monthly and current.day == 1:
        result.append(f'{current.replace(day=1)}-monthly.md')
    return result


def missing_reports(expected: list[str], existing: set[str]) -> list[str]:
    return [name for name in expected if name not in existing]


def main() -> int:
    deadline = datetime.strptime(sys.argv[1], '%H:%M').time() if len(sys.argv) > 1 and sys.argv[1] else None
    now = datetime.now(BEIJING)
    if deadline is not None:
        target = datetime.combine(now.date(), deadline, BEIJING)
        if now < target:
            time.sleep((target - now).total_seconds())
            now = datetime.now(BEIJING)
    day = now.date().isoformat()
    names = expected_reports(day)
    existing = {
        report.name for report in (ROOT / 'reports').iterdir()
        if report.is_file() and REPORT.fullmatch(report.name)
    }
    missing = missing_reports(names, existing)
    if not missing:
        print(f'{day}: 所有启用的周期报告均已存在，跳过生成')
        return 0
    outbox = ROOT / 'outbox'
    outbox.mkdir(exist_ok=True)
    missing_kinds = {name.rsplit('-', 1)[1].removesuffix('.md') for name in missing}
    for kind in ('daily', 'weekly', 'monthly'):
        if kind not in missing_kinds:
            continue
        report_day = next(name[:-len(f'-{kind}.md')] for name in missing
                          if name.endswith(f'-{kind}.md'))
        print(f'生成缺失报告：{report_day} {kind}')
        environment = os.environ.copy()
        environment['REPORT_PERIOD'] = kind
        environment['REPORT_DATE'] = report_day
        result = subprocess.run(['bash', 'scripts/daily.sh'], cwd=ROOT,
                                env=environment, check=False)
        if result.returncode:
            return result.returncode
    return 0


if __name__ == '__main__':
    raise SystemExit(main())
