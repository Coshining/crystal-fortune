import argparse
import logging
import sys
import time
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx

from .analyzer import analyze
from .automation.ai_logs import clean_expired
from .automation.periods import Period, plan
from .automation.schedule import scheduled_periods
from .collectors import collect
from .report import save
from .settings import ConfigurationError, Settings, load_settings, read_secret


def generate(period: Period, settings: Settings, folder: Path) -> None:
    started = time.monotonic()
    key = None if settings.ai.auth == 'none' else read_secret('AI_API_KEY')
    logging.info('开始采集：%s', period.title)
    with httpx.Client() as client:
        facts = collect(period.start, period.end, settings, client)
        logging.info('采集完成：观测 %d 条，热点 %d 条，缺失 %d 项，耗时 %.2f 秒',
                     len(facts.sources), len(facts.hotspots), len(facts.missing),
                     time.monotonic() - started)
    with httpx.Client() as client:
        result = analyze(facts, settings.ai, key, client, period)
    output = save(folder, period, result.markdown(facts, period))
    logging.info('%s 生成完成，推荐 %d 条，总耗时 %.2f 秒，已保存到 %s',
                 period.title, len(result.recommendations), time.monotonic() - started, output)
    print(output)


def main() -> int:
    logs = Path('logs')
    logs.mkdir(exist_ok=True)
    clean_expired(logs)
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
        settings = load_settings()
        if args.period == 'auto' and args.output == Path('outbox') and not args.date:
            periods = scheduled_periods(settings.schedule, Path('reports'))
        else:
            day = args.date or datetime.now(ZoneInfo('Asia/Shanghai')).date()
            periods = plan(day, args.period, settings.schedule)
        if not periods:
            logging.info('没有需要生成的报告')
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
    except ConfigurationError:
        logging.error('配置错误，请检查配置字段、模型地址和鉴权设置')
        print('请检查配置字段、模型地址和鉴权设置。')
        return 2
    except Exception as error:
        logging.error('生成失败：%s', type(error).__name__)
        print('生成失败，请查看 logs/daily.log。')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
