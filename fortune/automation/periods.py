from calendar import monthrange
from dataclasses import dataclass
from datetime import date, timedelta
from typing import Literal

from ..settings import ConfigurationError, ScheduleSettings


@dataclass(frozen=True)
class Period:
    kind: Literal['daily', 'weekly', 'monthly']
    label: str
    start: date
    end: date

    @property
    def filename(self) -> str:
        return f'{self.start}-{self.kind}.md'

    @property
    def title(self) -> str:
        span = str(self.start) if self.start == self.end else f'{self.start} 至 {self.end}'
        return f'{span} 水晶佩戴{self.label}'


def plan(day: date, mode: str, schedule: ScheduleSettings | None) -> list[Period]:
    auto = mode == 'auto'
    if auto and schedule and schedule.timezone != 'Asia/Shanghai':
        raise ConfigurationError('自动调度要求 schedule.timezone 为 Asia/Shanghai。')
    periods = []
    if mode == 'daily' or (auto and (schedule is None or schedule.daily)):
        periods.append(Period('daily', '日报', day, day))
    if mode == 'weekly' or (auto and schedule and schedule.weekly and day.weekday() == 0):
        start = day - timedelta(days=day.weekday())
        periods.append(Period('weekly', '周报', start, start + timedelta(days=6)))
    if mode == 'monthly' or (auto and schedule and schedule.monthly and day.day == 1):
        last = monthrange(day.year, day.month)[1]
        periods.append(Period('monthly', '月报', day.replace(day=1), day.replace(day=last)))
    return periods
