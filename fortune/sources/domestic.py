from collections.abc import Iterable
from dataclasses import dataclass
from datetime import datetime
from functools import partial

from pydantic import BaseModel, Field

from ..settings import CollectorSettings
from .common import Batch, Unavailable, clean


class WeiboItem(BaseModel):
    word: str = ''
    is_ad: bool = False


class WeiboBoard(BaseModel):
    realtime: list[WeiboItem]


class WeiboResponse(BaseModel):
    data: WeiboBoard


class ToutiaoItem(BaseModel):
    title: str = Field(default='', alias='Title')


class ToutiaoResponse(BaseModel):
    data: list[ToutiaoItem]


@dataclass(frozen=True)
class Headline:
    title: str
    published: datetime | None = None
    updated: bool = False


def headlines(batch: Batch, source: str, items: Iterable[Headline], limit: int) -> list[str]:
    rows: list[str] = []
    matched = False
    for item in items:
        title = clean(item.title)
        identity = ''.join(char for char in title.casefold() if char.isalnum())
        if not identity:
            continue
        matched = True
        if identity in batch.seen:
            continue
        batch.seen.add(identity)
        stamp = f'采集 {batch.now:%Y-%m-%d %H:%M}'
        if item.published:
            action = '更新' if item.updated else '发布'
            stamp = f'{action} {item.published:%Y-%m-%d %H:%M}'
        rows.append(f'{source}（{stamp} 北京时间）外部标题：「{title}」')
        if len(rows) >= limit:
            break
    if not matched:
        raise Unavailable('无符合条件的标题')
    return rows


def _board(batch: Batch, source: str, limit: int) -> list[str]:
    if source == '微博热搜':
        raw = batch.get('https://weibo.com/ajax/side/hotSearch')
        weibo = WeiboResponse.model_validate_json(raw)
        items = [Headline(entry.word) for entry in weibo.data.realtime if not entry.is_ad]
    else:
        raw = batch.get('https://www.toutiao.com/hot-event/hot-board/?origin=toutiao_pc')
        toutiao = ToutiaoResponse.model_validate_json(raw)
        items = [Headline(entry.title) for entry in toutiao.data]
    return headlines(batch, source, items, limit)


def domestic(batch: Batch, config: CollectorSettings) -> None:
    for source, enabled in (('微博热搜', config.weibo), ('头条热榜', config.toutiao)):
        if enabled:
            batch.run(source, partial(_board, batch, source, config.per_source))
        else:
            batch.omit(source, '已关闭')
