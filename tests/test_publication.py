from datetime import date
from pathlib import Path
from unittest import TestCase

from fortune.collectors import Observations
from fortune.report import Daily, Recommendation, ReportRuleError

ROOT = Path(__file__).resolve().parents[1]
KNOWLEDGE = (ROOT / 'docs/水晶运势-每日分析提示词-整合版.md').read_text(encoding='utf-8')
DAY = date(2026, 12, 23)
FACTS = Observations(day=DAY, end=DAY, solar_term='冬至', term_start=date(2026, 12, 22))


class PublicationTests(TestCase):
    def setUp(self) -> None:
        items = [Recommendation(name=name, scene='日常', reason='便于搭配', identity='饰品',
                                symbolism='常被联想为平静', wear='手链', care='避免磕碰')
                 for name in ('茶晶', '月光石')]
        self.report = Daily(recommendations=items, overview='日常搭配', basis='节气', caution='注意保养',
                            title='通勤搭配', body='茶晶和月光石适合日常搭配。' * 14,
                            tags=['#搭配', '#水晶', '#通勤', '#饰品', '#手链'])

    def test_moonstone_wear_and_explicit_disclaimers(self) -> None:
        self.report.recommendations[1].wear = (
            '耳饰、项链或细手链；睡前可放在床头、书桌一角，当作安顿情绪的仪式性摆放，不宣称助眠效果')
        self.report.caution = '如有持续失眠，请咨询医生；水晶不能替代治疗或急救。'
        self.report.overview = '不保证招财效果，不能防辐射。'
        self.report.check(KNOWLEDGE, FACTS)

    def test_claims_and_mixed_statements_remain_blocked(self) -> None:
        for text, word in [('月光石具有助眠功效', '助眠'), ('黄水晶能够招财', '招财'),
                           ('茶晶可以防辐射', '防辐射'), ('并非不能助眠', '助眠'),
                           ('不宣称助眠效果，但能助眠', '助眠'), ('不保证招财效果，但能转运', '转运'),
                           ('水晶不能替代治疗，但一定会改善睡眠', '一定会'), ('保证收益', '保证收益')]:
            with self.subTest(text=text):
                self.report.recommendations[1].wear = text
                with self.assertRaises(ReportRuleError) as raised:
                    self.report.check(KNOWLEDGE, FACTS)
                self.assertIn('recommendations[1].wear', str(raised.exception))
                self.assertIn(word, str(raised.exception))

    def test_links_are_blocked_without_echoing_the_destination(self) -> None:
        for link in ('https://private.example', 'private.example.com', '[详情](private)', '<private>'):
            with self.subTest(link=link):
                self.report.body = '茶晶和月光石适合日常搭配。' * 14 + '不宣称助眠效果。' + link
                with self.assertRaises(ReportRuleError) as raised:
                    self.report.check(KNOWLEDGE, FACTS)
                self.assertIn('body', str(raised.exception))
                self.assertNotIn('private', str(raised.exception))

    def test_hashtags_cannot_claim_effects(self) -> None:
        self.report.tags[2] = '#助眠'
        with self.assertRaisesRegex(ReportRuleError, r'tags\[2\].*助眠'):
            self.report.check(KNOWLEDGE, FACTS)
