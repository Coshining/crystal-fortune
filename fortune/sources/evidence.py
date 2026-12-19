import logging
import re
from dataclasses import dataclass
from typing import Literal
from urllib.parse import quote

import httpx
from bs4 import BeautifulSoup, ParserRejectedMarkup

from ..settings import CollectorSettings
from .common import Batch, Unavailable, clean

LinkKind = Literal['新闻原文', '话题页', '搜索页', '聚合入口', '讨论页', '无安全链接']
Level = Literal['来源摘要', '正文节选', '网页描述', '仅标题']
LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class Link:
    kind: LinkKind
    url: str = ''


@dataclass(frozen=True)
class Evidence:
    level: Level
    text: str = ''


def public_link(source: str, title: str, raw: str) -> Link:
    # 仅保留来源与路径同时匹配的规范地址，不采用订阅中的跳转参数。
    url = re.split(r'[?#]', raw, 1)[0]
    if len(url) > 1600:
        url = ''
    if source == 'BBC' and re.fullmatch(
            r'https://www\.bbc\.(?:com|co\.uk)/news/(?:articles/[a-z0-9]+|(?:[a-z0-9-]+/)*[a-z0-9-]+-[0-9]{6,})/?', url):
        return Link('新闻原文', url)
    if source == 'The Guardian' and re.fullmatch(
            r'https://www\.theguardian\.com/[a-z0-9-]+/[0-9]{4}/[a-z]{3}/[0-9]{2}/[a-z0-9-]+/?', url):
        return Link('新闻原文', url)
    if source == 'Google News' and re.fullmatch(r'https://news\.google\.com/(?:rss/)?articles/[\w-]+', url, re.ASCII):
        return Link('聚合入口', url)
    if source == 'Reddit 世界新闻热门' and re.fullmatch(
            r'https://www\.reddit\.com/r/worldnews/comments/[a-z0-9]+/(?:[a-z0-9_-]+/?)?', url):
        return Link('讨论页', url)
    query = quote(title, safe='')
    if source == '微博热搜':
        return Link('搜索页', 'https://s.weibo.com/weibo?q=' + query)
    if source == '百度热搜':
        return Link('搜索页', 'https://www.baidu.com/s?wd=' + query)
    if source == '头条热榜':
        if re.fullmatch(r'https://www\.toutiao\.com/trending/[0-9]+/?', url):
            return Link('话题页', url)
        return Link('搜索页', 'https://so.toutiao.com/search?keyword=' + query)
    if source == '知乎热榜':
        if re.fullmatch(r'https://www\.zhihu\.com/question/[0-9]+/?', url):
            return Link('话题页', url)
        return Link('搜索页', 'https://www.zhihu.com/search?type=content&q=' + query)
    return Link('无安全链接')


def identity(text: str) -> str:
    return ''.join(char for char in text.casefold() if char.isalnum())


def _useful(text: str, title: str, limit: int) -> str:
    text = clean(text, limit)
    extra = identity(text).replace(identity(title), '')
    if len(extra) < 12 or identity(text) in identity(title):
        return ''
    if re.search(r'^(?:enable javascript|please enable|access denied|sign in to|subscribe to|提交者|submitted by)', text, re.I):
        return ''
    return text


def _page(raw: bytes, title: str, limit: int) -> Evidence:
    tree = BeautifulSoup(raw, 'html.parser', from_encoding='utf-8')
    for tag in tree.select('nav, aside, footer, script, style, form, noscript, [hidden]'):
        tag.decompose()
    paragraphs = tree.select('article p, [itemprop="articleBody"] p, [data-component="text-block"] p')
    body = _useful(' '.join(tag.get_text(' ', strip=True) for tag in paragraphs), title, limit)
    if body:
        return Evidence('正文节选', body)
    for meta in tree.select('meta[name="description"], meta[property="og:description"]'):
        description = _useful(str(meta.get('content', '')), title, limit)
        if description:
            return Evidence('网页描述', description)
    return Evidence('仅标题')


def _summary(summary: str, source: str, title: str, limit: int) -> str:
    summary = summary[:8000]
    if not summary or not clean(summary, limit):
        return ''
    if '<' not in summary:
        return _useful(summary, title, limit)
    tree = BeautifulSoup(summary, 'html.parser')
    if source in ('Google News', 'Reddit 世界新闻热门'):
        for tag in tree.select('a, font, ol, ul'):
            tag.decompose()
    for anchor in tree.select('a'):
        if re.search('continue reading|read more|阅读全文', anchor.get_text(), re.I):
            anchor.decompose()
    return _useful(tree.get_text(' ', strip=True), title, limit)


def evidence(batch: Batch, config: CollectorSettings, source: str, title: str, summary: str, link: Link) -> Evidence:
    try:
        text = _summary(summary, source, title, config.detail_chars)
        if text:
            return Evidence('来源摘要', text)
    except (ParserRejectedMarkup, ValueError, RecursionError):
        LOGGER.info('热点摘要解析失败：%s', source)
    if link.kind != '新闻原文' or batch.page_attempts >= config.detail_pages:
        return Evidence('仅标题')
    batch.page_attempts += 1
    try:
        raw = batch.get(link.url, timeout=config.detail_timeout, article=True)
        return _page(raw, title, config.detail_chars)
    except (httpx.HTTPError, Unavailable, ValueError, ParserRejectedMarkup, RecursionError) as exc:
        LOGGER.info('热点详情降级：%s，%s', source, type(exc).__name__)
        return Evidence('仅标题')
