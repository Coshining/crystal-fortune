from datetime import date, timedelta
from functools import partial

import httpx
import sxtwl
from pydantic import BaseModel, Field

from .settings import CollectorSettings, Settings
from .sources.astronomy import astronomy
from .sources.common import Batch
from .sources.domestic import domestic
from .sources.hotspots import Hotspot
from .sources.international import international
from .sources.weather import weather

TERMS = '冬至 小寒 大寒 立春 雨水 惊蛰 春分 清明 谷雨 立夏 小满 芒种 夏至 小暑 大暑 立秋 处暑 白露 秋分 寒露 霜降 立冬 小雪 大雪'.split()


class Observations(BaseModel):
    day: date
    end: date
    solar_term: str
    term_start: date
    missing: tuple[str, ...] = ()
    sources: list[str] = Field(default_factory=list)
    hotspots: list[Hotspot] = Field(default_factory=list)


def _terms(batch: Batch) -> tuple[str, date]:
    # 按上海公历日回溯到最近一个节气，含跨年和交节当日。
    for offset in range(20):
        current = batch.day - timedelta(days=offset)
        lunar = sxtwl.fromSolar(current.year, current.month, current.day)
        if lunar.hasJieQi():
            term = TERMS[lunar.getJieQi()]
            batch.lines.append(f'sxtwl：{current} 进入{term}（北京时间）')
            break
    else:
        raise ValueError('节气不可用')
    for offset in range(1, (batch.end - batch.day).days + 1):
        later = batch.day + timedelta(days=offset)
        lunar = sxtwl.fromSolar(later.year, later.month, later.day)
        if lunar.hasJieQi():
            batch.lines.append(f'sxtwl：{later} 进入{TERMS[lunar.getJieQi()]}（北京时间）')
    return term, current


def collect(day: date, end: date, settings: Settings, client: httpx.Client) -> Observations:
    if end < day:
        raise ValueError('周期结束日不能早于起始日')
    batch = Batch(day, end, client)
    term, start = _terms(batch)
    options = settings.collectors or CollectorSettings()
    # 回补正在进行中的周/月也不以今天的数据替代起始日快照。
    for name, enabled, fetch in (
        ('国内热点', options.domestic, partial(domestic, batch, options)),
        ('国际热点', options.international, partial(international, batch, options)),
        ('天气', options.weather, partial(weather, batch, settings.weather)),
    ):
        if not enabled:
            batch.omit(name, '已关闭')
        elif batch.now.date() != day:
            batch.omit(name, '非起始日运行，不使用实时快照')
        else:
            batch.run(name, fetch)
    if options.astronomy:
        batch.run('星象', partial(astronomy, batch))
    else:
        batch.omit('星象', '已关闭')
    return Observations(day=day, end=end, solar_term=term, term_start=start,
                        missing=tuple(batch.missing), sources=batch.lines, hotspots=batch.hotspots)
