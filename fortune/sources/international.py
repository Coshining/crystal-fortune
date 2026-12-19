from calendar import timegm
from datetime import datetime, timedelta
from functools import partial
from io import BytesIO
from time import struct_time
from urllib.parse import urlencode

import feedparser
from pydantic import BaseModel, ConfigDict

from ..settings import CollectorSettings
from .common import SHANGHAI, Batch
from .hotspots import Headline, collect_source, headlines


class Article(BaseModel):
    model_config = ConfigDict(arbitrary_types_allowed=True)
    title: str = ''
    link: str = ''
    summary: str = ''
    published_parsed: struct_time | None = None
    updated_parsed: struct_time | None = None


def _google(config: CollectorSettings) -> str:
    language = config.language
    region = config.region
    # Google News 会把裸语言重定向到本地化版本，例如 en → en-US。
    locale = language if '-' in language else f'{language}-{region}'
    edition = language.split('-', 1)[0]
    params = [('hl', locale), ('gl', region), ('ceid', f'{region}:{edition}')]
    keywords = [word for word in config.keywords if word]
    if keywords:
        params.append(('q', ' OR '.join(keywords)))
    path = '/search' if keywords else ''
    return f'https://news.google.com/rss{path}?{urlencode(params)}'


def _feed(batch: Batch, config: CollectorSettings, source: str, url: str) -> None:
    # 仅传入已下载的内容，时间由 feedparser 统一为 UTC，再转为北京时间。
    entries = feedparser.parse(BytesIO(batch.get(url))).entries
    keywords = [word.casefold() for word in config.keywords if word]
    items: list[Headline] = []
    for raw in entries:
        article = Article.model_validate(raw)
        stamp = article.published_parsed or article.updated_parsed
        if not stamp:
            continue
        published = datetime.fromtimestamp(timegm(stamp), SHANGHAI)
        if not batch.now - timedelta(hours=24) <= published <= batch.now:
            continue
        if keywords and not any(word in article.title.casefold() for word in keywords):
            continue
        items.append(Headline(article.title, article.link, article.summary, published,
                              updated=article.published_parsed is None))
    headlines(batch, source, items, config)


def international(batch: Batch, config: CollectorSettings) -> None:
    feeds = (
        ('Google News', config.google_news, _google(config)),
        ('BBC', config.bbc, 'https://feeds.bbci.co.uk/news/world/rss.xml'),
        ('The Guardian', config.guardian, 'https://www.theguardian.com/world/rss'),
        ('Reddit 世界新闻热门', config.reddit, 'https://www.reddit.com/r/worldnews/.rss'),
    )
    for source, enabled, url in feeds:
        if enabled:
            collect_source(batch, source, partial(_feed, batch, config, source, url))
        else:
            batch.omit(source, '已关闭')
