from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase

from fortune.automation.schedule import scheduled_periods
from fortune.report import save
from fortune.settings import ConfigurationError, ScheduleSettings

ALL = ScheduleSettings(timezone='Asia/Shanghai', daily=True, weekly=True, monthly=True)


class ScheduleTests(TestCase):
    def setUp(self) -> None:
        folder = TemporaryDirectory()
        self.addCleanup(folder.cleanup)
        self.archive = Path(folder.name) / 'reports'

    def test_preheat_waits_only_until_beijing_1700(self) -> None:
        for start, seconds in [('08:50:00', 600), ('08:59:55', 5)]:
            with self.subTest(start=start):
                clock = iter([datetime.fromisoformat(f'2026-12-20T{start}Z'),
                              datetime.fromisoformat('2026-12-20T09:00:00Z')])
                waits: list[float] = []
                due = scheduled_periods(None, self.archive, now=clock.__next__, wait=waits.append)
                self.assertEqual(waits, [seconds])
                self.assertEqual([period.filename for period in due], ['2026-12-20-daily.md'])

    def test_primary_fallback_and_delayed_duplicate_only_fill_missing_periods(self) -> None:
        def run(stamp: str) -> list[str]:
            due = scheduled_periods(ALL, self.archive, now=lambda: datetime.fromisoformat(stamp),
                                    wait=lambda _: self.fail('不应等待'))
            return [period.filename for period in due]

        self.assertEqual(run('2024-01-01T09:00:00Z'),
                         ['2024-01-01-daily.md', '2024-01-01-weekly.md', '2024-01-01-monthly.md'])
        due = scheduled_periods(ALL, self.archive, now=lambda: datetime.fromisoformat('2024-01-01T17:00:00+08:00'))
        for period in due[:2]:
            save(self.archive, period, '已归档')
        self.assertEqual(run('2024-01-01T10:00:00Z'), ['2024-01-01-monthly.md'])
        save(self.archive, due[2], '已归档')
        self.assertEqual(run('2024-01-01T15:10:22Z'), [])

    def test_late_runs_recover_the_previous_day_once(self) -> None:
        for instant, expected in [
            ('2026-12-22T02:48:05+08:00', ['2026-12-21-daily.md', '2026-12-21-weekly.md']),
            ('2026-12-23T00:15:06+08:00', ['2026-12-22-daily.md']),
            ('2026-12-23T00:36:46+08:00', []),
            ('2026-12-23T01:23:15+08:00', []),
        ]:
            with self.subTest(instant=instant):
                due = scheduled_periods(ALL, self.archive, now=lambda: datetime.fromisoformat(instant),
                                        wait=lambda _: self.fail('跨日补跑不应等待'))
                self.assertEqual([period.filename for period in due], expected)
                for period in due:
                    save(self.archive, period, '已归档')

    def test_date_boundaries(self) -> None:
        for instant, expected in [
            ('2024-12-30T09:00:00Z', ['2024-12-30-daily.md', '2024-12-30-weekly.md']),
            ('2024-12-31T15:59:59Z', ['2024-12-31-daily.md']),
            ('2024-12-31T16:00:00Z', ['2024-12-31-daily.md']),
            ('2025-01-01T16:01:00Z', ['2025-01-01-daily.md', '2025-01-01-monthly.md']),
            ('2025-01-01T09:00:00Z', ['2025-01-01-daily.md', '2025-01-01-monthly.md']),
            ('2025-02-01T09:00:00Z', ['2025-02-01-daily.md', '2025-02-01-monthly.md']),
        ]:
            with self.subTest(instant=instant):
                due = scheduled_periods(ALL, self.archive, now=lambda: datetime.fromisoformat(instant),
                                        wait=lambda _: self.fail('不应等待'))
                self.assertEqual([period.filename for period in due], expected)

    def test_disabled_and_wrong_timezone(self) -> None:
        def now() -> datetime:
            return datetime.fromisoformat('2024-01-01T09:00:00Z')

        disabled = ScheduleSettings(timezone='Asia/Shanghai', daily=False)
        self.assertEqual(scheduled_periods(disabled, self.archive, now=now), [])
        with self.assertRaises(ConfigurationError):
            scheduled_periods(ScheduleSettings(timezone='UTC', daily=True), self.archive, now=now)
