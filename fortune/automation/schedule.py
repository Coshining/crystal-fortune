import logging
import time
from collections.abc import Callable
from datetime import datetime, timedelta
from pathlib import Path

from ..settings import ScheduleSettings
from ..sources.common import SHANGHAI
from .periods import Period, plan


def scheduled_periods(schedule: ScheduleSettings | None, archive: Path, *,
                      now: Callable[[], datetime] = lambda: datetime.now(SHANGHAI),
                      wait: Callable[[float], None] = time.sleep) -> list[Period]:
    current = now().astimezone(SHANGHAI)
    target = current.replace(hour=17, minute=0, second=0, microsecond=0)
    logging.info('定时检查：北京时间 %s', current.isoformat())
    # 与 daily.yml 的 16:50 预热对应。此前派发的任务只检查昨日，不提前采集今日。
    if current < target - timedelta(minutes=10):
        target -= timedelta(days=1)
        logging.info('跨日检查：仅补 %s 缺失的报告', target.date())

    delay = (target - current).total_seconds()
    due = plan(target.date(), 'auto', schedule)
    missing = [period for period in due if not (archive / period.filename).is_file()]
    if missing and delay > 0:
        logging.info('等待 %.1f 秒至北京时间 17:00', delay)
        wait(delay)
        resumed = now().astimezone(SHANGHAI)
        if resumed < target or resumed.date() != target.date():
            logging.warning('唤醒时间不在当日采集时段，跳过')
            return []
    return missing
