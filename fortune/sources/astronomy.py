from contextlib import closing
from datetime import datetime, time, timedelta
from importlib.resources import as_file, files
from pathlib import Path

from .common import SHANGHAI, Batch

PLANETS = (('mercury', '水星'), ('venus', '金星'), ('mars', '火星'),
           ('jupiter barycenter', '木星系统质心'), ('saturn barycenter', '土星系统质心'))
PHASES = ('新月', '上弦月', '满月', '下弦月')


def astronomy(batch: Batch) -> list[str]:
    # 延迟加载：星历不可用时节气及网络来源仍可正常工作。
    from skyfield import almanac
    from skyfield.api import load, load_file
    from skyfield.framelib import ecliptic_frame

    cached = Path.home() / '.skyfield' / 'de421.bsp'
    resource = cached if cached.is_file() else files('skyfield_data').joinpath('data', 'de421.bsp')
    scale = load.timescale(builtin=True)
    start = datetime.combine(batch.day, time.min, SHANGHAI)
    stop = datetime.combine(batch.end + timedelta(days=1), time.min, SHANGHAI)
    instant = scale.from_datetime(start + timedelta(hours=12))
    with as_file(resource) as path, closing(load_file(str(path))) as eph:
        angle = almanac.moon_phase(eph, instant).degrees
        label = f'Skyfield DE421（{batch.day} 北京时间 12:00）'
        lines = [f'{label}月相角 {angle:.2f}°（新月 0°，满月 180°）']
        times, phases = almanac.find_discrete(scale.from_datetime(start), scale.from_datetime(stop),
                                              almanac.moon_phases(eph))
        for event, phase in zip(times, phases):
            when = event.astimezone(SHANGHAI)
            if start <= when < stop:
                lines.append(f'Skyfield DE421（{when:%Y-%m-%d %H:%M} 北京时间）{PHASES[int(phase)]}')

        # 地心视黄经以前后各半小时的最短有向差判定视运动，跨 0° 仍有效。
        positions = [eph['earth'].at(instant + hours / 24) for hours in (-0.5, 0, 0.5)]
        for target, name in PLANETS:
            before, center, after = [
                position.observe(eph[target]).apparent().frame_latlon(ecliptic_frame)[1].degrees
                for position in positions
            ]
            delta = (after - before + 180) % 360 - 180
            motion = '近留' if abs(delta) < 0.00001 else ('逆行' if delta < 0 else '顺行')
            lines.append(f'{label}{name}地心视黄经 {center:.2f}°，{motion}（视运动）')
    return lines
