import argparse
import logging
import sys
import time
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

from .analyzer import analyze
from .automation.periods import Period, plan
from .collectors import collect
from .report import save
from .settings import ConfigurationError, Settings, load_settings, read_secret


def generate(period: Period, settings: Settings, folder: Path) -> None:
    key = None if settings.ai.auth == 'none' else read_secret('AI_API_KEY')
    logging.info('开始采集：%s', period.title)
    with httpx.Client() as client:
        facts = collect(period.start, period.end, settings, client)
        logging.info('%s，缺失 %d 项', period.title, len(facts.missing))
    with httpx.Client() as client:
        result = analyze(facts, settings.ai, key, client, period)
    output = save(folder, period, result.markdown(facts, period))
    logging.info('%s 生成完成，已保存到 %s', period.title, output.resolve())
    print(output)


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
    if sys.platform == 'win32':
        logging.getLogger().addHandler(logging.StreamHandler(sys.stdout))
    logging.getLogger('httpx').setLevel(logging.WARNING)
    parser = argparse.ArgumentParser()
    parser.add_argument('--period', choices=['daily', 'weekly', 'monthly', 'auto'], default='daily')
    parser.add_argument('--output', type=Path, choices=[Path('reports'), Path('outbox')], default=Path('reports'))
    parser.add_argument('--date', type=date.fromisoformat)
    args = parser.parse_args()
    try:
        day = args.date or datetime.now(ZoneInfo('Asia/Shanghai')).date()
        settings = load_settings()
        periods = plan(day, args.period, settings.schedule)
        if not periods:
            logging.info('%s 无启用且到期的报告', day)
        failed = False
        for period in periods:
            try:
                generate(period, settings, args.output)
            except ConfigurationError:
                raise
            except Exception as error:
                logging.error('%s 生成失败：%s', period.title, type(error).__name__)
                print(f'{period.label}生成失败，请查看 logs/daily.log。')
                failed = True
        return int(failed)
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
