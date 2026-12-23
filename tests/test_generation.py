import logging
import os
import shutil
import sys
from contextlib import chdir
from datetime import datetime
from pathlib import Path
from tempfile import TemporaryDirectory
from unittest import TestCase
from unittest.mock import patch

import httpx

from fortune.__main__ import main
from fortune.analyzer import Choice, Completion, Message
from fortune.report import Daily, Recommendation

ROOT = Path(__file__).resolve().parents[1]
CONFIG = '''
ai:
  base_url: http://localhost
  model: fixture
  auth: none
  timeout_seconds: 1
  attempts: 1
collectors: {domestic: false, international: false, weather: false, astronomy: false}
schedule: {timezone: Asia/Shanghai, daily: true}
'''


def model_response() -> httpx.Response:
    item = Recommendation(name='白水晶', scene='通勤', reason='搭配简单', identity='石英晶体',
                          symbolism='常被联想为清晰', wear='手链', care='避免磕碰')
    report = Daily(recommendations=[item], overview='日常搭配', basis='节气', caution='注意保养',
                   title='通勤搭配', body='白水晶适合日常通勤穿搭。' * 15,
                   tags=['#搭配', '#水晶', '#通勤', '#饰品', '#手链'])
    message = Message(role='assistant', content=report.model_dump_json())
    response = Completion(choices=[Choice(message=message)])
    return httpx.Response(200, content=response.model_dump_json(), request=httpx.Request('POST', 'http://localhost'))


class GenerationTests(TestCase):
    def setUp(self) -> None:
        folder = self.enterContext(TemporaryDirectory())
        self.enterContext(chdir(folder))
        Path('docs').mkdir()
        shutil.copy(ROOT / 'docs/水晶运势-每日分析提示词-整合版.md', 'docs')
        shutil.copy(ROOT / 'prompt.txt', '.')

    def invoke(self, *args: str) -> int:
        with patch.object(sys, 'argv', ['fortune', '--output', 'outbox', *args]), \
             patch.object(logging.root, 'handlers', []), patch.object(logging.root, 'level', logging.INFO):
            try:
                return main()
            finally:
                for handler in logging.root.handlers:
                    handler.close()

    def test_primary_archive_duplicate_and_manual_rerun(self) -> None:
        with patch.dict(os.environ, GITHUB_ACTIONS='true', REPORT_CONFIG_YAML=CONFIG), \
             patch('fortune.automation.schedule.datetime') as clock, \
             patch.object(httpx.Client, 'post', return_value=model_response()) as model:
            clock.now.side_effect = [datetime.fromisoformat(f'2026-12-20T{hour}:00:00Z') for hour in ('09', '10')]
            self.assertEqual(self.invoke('--period', 'auto'), 0)
            report = Path('outbox/2026-12-20-daily.md')
            self.assertIn('白水晶', report.read_text(encoding='utf-8'))
            self.assertEqual(model.call_count, 1)

            Path('reports').mkdir()
            report.replace(Path('reports') / report.name)
            self.assertEqual(self.invoke('--period', 'auto'), 0)
            self.assertFalse(report.exists())
            self.assertEqual(model.call_count, 1)

            os.environ['REPORT_CONFIG_YAML'] = CONFIG.replace('daily: true', 'daily: false')
            self.assertEqual(self.invoke('--period', 'daily', '--date', '2026-12-20'), 0)
            self.assertTrue(report.is_file())
            self.assertEqual(model.call_count, 2)

    def test_after_midnight_does_not_fetch_live_weather_or_news(self) -> None:
        instant = datetime.fromisoformat('2026-12-23T00:15:06+08:00')
        config = CONFIG.replace('domestic: false, international: false, weather: false, ', '')
        with patch.dict(os.environ, GITHUB_ACTIONS='true', REPORT_CONFIG_YAML=config), \
             patch('fortune.automation.schedule.datetime') as clock, \
             patch('fortune.sources.common.datetime') as observation_clock, \
             patch.object(httpx.Client, 'send', side_effect=AssertionError('不应请求实时数据')) as live, \
             patch.object(httpx.Client, 'post', return_value=model_response()):
            clock.now.return_value = observation_clock.now.return_value = instant
            self.assertEqual(self.invoke('--period', 'auto'), 0)
            live.assert_not_called()
            report = Path('outbox/2026-12-22-daily.md').read_text(encoding='utf-8')
            for source in ('国内热点', '国际热点', '天气'):
                self.assertIn(f'{source}（非起始日运行，不使用实时快照）', report)
