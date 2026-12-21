import logging
import time
from collections.abc import Callable
from datetime import datetime
from pathlib import Path

from ..settings import ScheduleSettings
from ..sources.common import SHANGHAI
from .periods import Period, plan


def scheduled_periods(schedule: ScheduleSettings | None, archive: Path, *,
                      now: Callable[[], datetime] = lambda: datetime.now(SHANGHAI),
                      wait: Callable[[float], None] = time.sleep) -> list[Period]:
    current = now().astimezone(SHANGHAI)
    target = current.replace(hour=17, minute=0, second=0, microsecond=0)
    delay = (target - current).total_seconds()
    logging.info('定时检查：北京时间 %s', current.isoformat())
    # 昨日事件可能在午夜后才派发，不能提前生成新一天的报告。
    if delay > 600:
        logging.warning('尚未进入当天的预热窗口，跳过过期事件')
        return []

    due = plan(current.date(), 'auto', schedule)
    missing = [period for period in due if not (archive / period.filename).is_file()]
    if missing and delay > 0:
        logging.info('等待 %.1f 秒至北京时间 17:00', delay)
        wait(delay)
        resumed = now().astimezone(SHANGHAI)
        if resumed < target or resumed.date() != target.date():
            logging.warning('唤醒时间不在当日采集时段，跳过')
            return []
    return missing
