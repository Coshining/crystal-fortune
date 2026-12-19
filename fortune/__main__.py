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
from .settings import ConfigurationError, load_settings, read_secret


def main() -> int:
    logs = Path('logs')
    logs.mkdir(exist_ok=True)
    for old in logs.glob('daily*.log*'):
        if old.stat().st_mtime < time.time() - 30 * 86400:
            old.unlink()
    active = logs / 'daily.log'
    from logging.handlers import TimedRotatingFileHandler
    logging.basicConfig(level=logging.INFO, format='%(asctime)s %(levelname)s %(message)s',
                        handlers=[TimedRotatingFileHandler(active, when='midnight', backupCount=29,
                                                           encoding='utf-8')])
    logging.getLogger('httpx').setLevel(logging.WARNING)
    parser = argparse.ArgumentParser()
    parser.add_argument('--period', choices=['daily'], default='daily')
    parser.add_argument('--output', type=Path, choices=[Path('reports'), Path('outbox')], default=Path('reports'))
    parser.add_argument('--date', type=date.fromisoformat)
    args = parser.parse_args()
    try:
        day = args.date or datetime.now(ZoneInfo('Asia/Shanghai')).date()
        settings = load_settings()
        key = None if settings.ai.auth == 'none' else read_secret('AI_API_KEY')
        with httpx.Client() as client:
            facts = collect(day, day, settings, client)
            logging.info('日报 %s，缺失 %d 项', day, len(facts.missing))
        with httpx.Client() as client:
            result = analyze(facts, settings.ai, key, client)
        output = save(args.output, facts, result.markdown(facts))
        logging.info('生成 %s', output)
        print(output)
        return 0
    except ConfigurationError as error:
        logging.error('配置错误：%s', error)
        print(error)
        return 2
    except Exception as error:
        logging.error('生成失败：%s', type(error).__name__)
        print('生成失败，请查看 logs/daily.log。')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
