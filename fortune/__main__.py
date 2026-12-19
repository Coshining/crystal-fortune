import argparse
import logging
import os
import time
from datetime import date, datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import httpx
import yaml
from dotenv import load_dotenv
from pydantic import SecretStr

from .analyzer import Settings, analyze
from .collectors import collect
from .preview import preview_response
from .report import save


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
    parser.add_argument('--preview', action='store_true')
    args = parser.parse_args()
    try:
        day = args.date or datetime.now(ZoneInfo('Asia/Shanghai')).date()
        settings = Settings.model_validate(yaml.safe_load(Path('config.yaml').read_text(encoding='utf-8-sig')))
        facts = collect(day)
        logging.info('日报 %s，缺失项：%s', day, '、'.join(facts.missing))
        if args.preview:
            key = SecretStr('offline')
            transport = httpx.MockTransport(preview_response)
        else:
            load_dotenv('.env', interpolate=False)
            if not os.getenv('OPENAI_API_KEY', '').strip():
                print('请配置 OPENAI_API_KEY，或使用离线预览。')
                return 2
            key = SecretStr(os.environ['OPENAI_API_KEY'])
            transport = None
        with httpx.Client(transport=transport) as client:
            result = analyze(facts, settings, key, client)
        text = result.markdown(facts)
        if args.preview:
            text = '> 离线预览：仅节气为真实计算，示例文案未调用模型。\n\n' + text
        output = save(Path('preview' if args.preview else 'reports'), facts, text)
        logging.info('生成 %s', output)
        print(output)
        return 0
    except Exception as error:
        logging.error('生成失败：%s', type(error).__name__)
        print('生成失败，请查看 logs/daily.log。')
        return 1


if __name__ == '__main__':
    raise SystemExit(main())
