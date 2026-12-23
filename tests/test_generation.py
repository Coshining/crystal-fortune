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
from fortune.analyzer import Choice, Completion, Message, Request
from fortune.automation.ai_logs import ModelOutput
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


def model_response(wear: str = '手链') -> httpx.Response:
    item = Recommendation(name='白水晶', scene='通勤', reason='搭配简单', identity='石英晶体',
                          symbolism='常被联想为清晰', wear=wear, care='避免磕碰')
    report = Daily(recommendations=[item], overview='日常搭配', basis='节气', caution='注意保养',
                   title='通勤搭配', body='白水晶适合日常通勤穿搭。' * 15,
                   tags=['#搭配', '#水晶', '#通勤', '#饰品', '#手链'])
    message = Message(role='assistant', content=report.model_dump_json())
    response = Completion(choices=[Choice(message=message)])
    return httpx.Response(200, content=response.model_dump_json(), request=httpx.Request('POST', 'http://localhost'))


def service_error(status: int) -> httpx.Response:
    return httpx.Response(status, request=httpx.Request('POST', 'http://localhost'))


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

    def test_gateways_do_not_consume_corrections(self) -> None:
        config = CONFIG.replace('attempts: 1', 'attempts: 3')
        replies = [service_error(504), service_error(504), model_response('私有标记 https://private.example'),
                   model_response('不用水晶替代治疗')]
        with patch.dict(os.environ, GITHUB_ACTIONS='true', REPORT_CONFIG_YAML=config), \
             patch.object(httpx.Client, 'post', side_effect=replies) as model, patch('time.sleep'):
            self.assertEqual(self.invoke('--period', 'daily', '--date', '2026-12-23'), 0)
        log = Path('logs/daily.log').read_text(encoding='utf-8')
        request = Request.model_validate_json(model.call_args.kwargs['content'])
        for text in (log, request.messages[0].content):
            self.assertIn('recommendations[0].wear：禁止网址', text)
            self.assertNotIn('私有标记', text)
            self.assertNotIn('private.example', text)
        records = [ModelOutput.model_validate_json(p.read_bytes()) for p in sorted(Path('logs/ai').rglob('output.json'))]
        self.assertEqual([r.status for r in records], ['error', 'error', 'rejected', 'success'])
        self.assertEqual([r.http_status for r in records], [504, 504, 200, 200])
        report = Path('outbox/2026-12-23-daily.md').read_text(encoding='utf-8')
        self.assertIn('不用水晶替代治疗', report)
        self.assertEqual(report.count('免责声明：'), 1)

    def test_model_read_timeout_with_deployed_config(self) -> None:
        for base, override, expected in [(90, None, 180), (240, None, 240), (90, 210, 210)]:
            config = CONFIG.replace('timeout_seconds: 1', f'timeout_seconds: {base}')
            if override is not None:
                config = config.replace('  attempts:', f'  read_timeout_seconds: {override}\n  attempts:')
            with self.subTest(base=base, override=override), \
                 patch.dict(os.environ, GITHUB_ACTIONS='true', REPORT_CONFIG_YAML=config), \
                 patch.object(httpx.Client, 'post', return_value=model_response()) as model:
                self.assertEqual(self.invoke('--date', '2026-12-23'), 0)
                timeout = model.call_args.kwargs['timeout']
                self.assertEqual(timeout.read, expected)
                self.assertEqual((timeout.connect, timeout.write, timeout.pool), (base, base, base))

    def test_retry_limits_preserve_existing_report(self) -> None:
        config = CONFIG.replace('attempts: 1', 'attempts: 3\n  validation_attempts: 2')
        Path('outbox').mkdir()
        invalid = model_response('https://private.example')
        timeout = httpx.ReadTimeout('私有服务地址')
        for day, (case, replies, expected) in enumerate([
            ('鉴权失败不重试', [service_error(401)], ['error']),
            ('连续超时', [timeout, timeout, timeout], ['error'] * 3),
            ('连续拒绝', [invalid, invalid], ['rejected'] * 2),
            ('网络预算不重置', [timeout, timeout, invalid, service_error(504)], ['error', 'error', 'rejected', 'error']),
            ('修正预算不重置', [invalid, service_error(429), invalid], ['rejected', 'error', 'rejected']),
        ], start=1):
            date = f'2026-12-{day:02d}'
            report = Path(f'outbox/{date}-daily.md')
            report.write_text('旧报告', encoding='utf-8')
            with self.subTest(case=case), patch.dict(os.environ, GITHUB_ACTIONS='true', REPORT_CONFIG_YAML=config), \
                 patch.object(httpx.Client, 'post', side_effect=[*replies, model_response()]), patch('time.sleep'):
                self.assertEqual(self.invoke('--date', date), 1)
                outputs = sorted(Path(f'logs/ai/daily/{date}').rglob('output.json'))
                self.assertEqual([ModelOutput.model_validate_json(p.read_bytes()).status for p in outputs], expected)
                self.assertEqual(report.read_text(encoding='utf-8'), '旧报告')
        self.assertNotIn('私有服务地址', Path('logs/daily.log').read_text(encoding='utf-8'))
