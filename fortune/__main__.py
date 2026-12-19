import argparse
import logging
import time
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

from .analyzer import analyze
from .collectors import collect
from .report import save
from .settings import ConfigurationError, load_settings


def main() -> int:
    logs = Path('logs')
    logs.mkdir(exist_ok=True)
    for old in logs.glob('daily-*.log'):
        if old.stat().st_mtime < time.time() - 30 * 86400:
            old.unlink()
    active = logs / 'daily.log'
    if active.exists() and active.stat().st_mtime < time.time() - 30 * 86400:
        active.unlink()
    from logging.handlers import TimedRotatingFileHandler
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s',
                        handlers=[TimedRotatingFileHandler(active, when='midnight', backupCount=29,
                                                           encoding='utf-8')])
    logging.getLogger('httpx').setLevel(logging.WARNING)
    parser = argparse.ArgumentParser()
    parser.add_argument('--date', type=date.fromisoformat)
    args = parser.parse_args()
    try:
        day = args.date or datetime.now(ZoneInfo('Asia/Shanghai')).date()
        settings, key = load_settings()
        facts = collect(day)
        logging.info('日报 %s，缺失项：%s', day, '、'.join(facts.missing))
        with httpx.Client() as client:
            result = analyze(facts, settings, key, client)
        output = save(Path('reports'), facts, result.markdown(facts))
        logging.info('生成 %s', output)
        print(output)
        return 0
    except ConfigurationError as error:
        logging.error('模型配置错误：%s', error)
        print(error)
        return 2
    except Exception as error:
        logging.error('生成失败：%s', type(error).__name__)
        print('生成失败，请查看 logs/daily.log。')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
