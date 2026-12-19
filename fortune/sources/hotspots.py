import logging
from collections.abc import Callable, Iterable
from dataclasses import dataclass
from datetime import datetime
from typing import Literal

from pydantic import BaseModel, ConfigDict, Field

from ..settings import CollectorSettings
from .common import Batch, Unavailable, clean
from .evidence import Level, LinkKind, evidence, identity, public_link

LOGGER = logging.getLogger(__name__)


@dataclass(frozen=True)
class Headline:
    title: str
    link: str = ''
    summary: str = ''
    published: datetime | None = None
    updated: bool = False


class Hotspot(BaseModel):
    model_config = ConfigDict(frozen=True)
    ref: str = Field(pattern=r'^H[1-9][0-9]*$')
    source: Literal['微博热搜', '头条热榜', '百度热搜', '知乎热榜', 'Google News', 'BBC', 'The Guardian', 'Reddit 世界新闻热门']
    time: datetime
    time_kind: Literal['更新', '发布', '采集']
    title: str
    url: str
    link_kind: LinkKind
    evidence: Level
    detail: str


def headlines(batch: Batch, source: str, items: Iterable[Headline], config: CollectorSettings) -> None:
    matched = False
    count = 0
    for item in items:
        title = clean(item.title)
        key = identity(title)
        if not key:
            continue
        matched = True
        if key in batch.seen:
            continue
        link = public_link(source, title, item.link)
        detail = evidence(batch, config, source, title, item.summary, link)
        batch.hotspots.append(Hotspot(
            ref=f'H{len(batch.hotspots) + 1}', source=source, time=item.published or batch.now,
            time_kind=('更新' if item.updated else '发布') if item.published else '采集',
            title=title, url=link.url, link_kind=link.kind, evidence=detail.level, detail=detail.text,
        ))
        batch.seen.add(key)
        count += 1
        if count >= config.per_source:
            break
    if not count:
        raise Unavailable('去重后无新增标题' if matched else '无符合条件的标题')


def collect_source(batch: Batch, source: str, fetch: Callable[[], None]) -> bool:
    before = len(batch.hotspots)
    batch.run(source, fetch)
    rows = batch.hotspots[before:]
    details = sum(bool(item.detail) for item in rows)
    LOGGER.info('热点 %s：成功 %d 条，详情 %d 条，降级仅标题 %d 条', source, len(rows), details, len(rows) - details)
    return bool(rows)
