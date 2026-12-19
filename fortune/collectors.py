from datetime import date, timedelta

import sxtwl
from pydantic import BaseModel

TERMS = '冬至 小寒 大寒 立春 雨水 惊蛰 春分 清明 谷雨 立夏 小满 芒种 夏至 小暑 大暑 立秋 处暑 白露 秋分 寒露 霜降 立冬 小雪 大雪'.split()


class Observations(BaseModel):
    day: date
    solar_term: str
    term_start: date
    missing: tuple[str, ...] = ('国内热点', '国际热点', '天气', '星象')


def collect(day: date) -> Observations:
    # 按上海公历日回溯到最近一个节气，含跨年和交节当日。
    for offset in range(20):
        current = day - timedelta(days=offset)
        lunar = sxtwl.fromSolar(current.year, current.month, current.day)
        if lunar.hasJieQi():
            return Observations(day=day, solar_term=TERMS[lunar.getJieQi()], term_start=current)
    raise ValueError('节气不可用')
