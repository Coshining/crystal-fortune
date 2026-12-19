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


class BaiduItem(BaseModel):
    word: str = ''
    query: str = ''


class BaiduCard(BaseModel):
    content: list[BaiduItem] = Field(default_factory=list)


class BaiduBoard(BaseModel):
    cards: list[BaiduCard]


class BaiduResponse(BaseModel):
    data: BaiduBoard


class ZhihuQuestion(BaseModel):
    title: str = ''


class ZhihuItem(BaseModel):
    target: ZhihuQuestion | None = None


class ZhihuResponse(BaseModel):
    data: list[ZhihuItem]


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
    elif source == '头条热榜':
        raw = batch.get('https://www.toutiao.com/hot-event/hot-board/?origin=toutiao_pc')
        toutiao = ToutiaoResponse.model_validate_json(raw)
        items = [Headline(entry.title) for entry in toutiao.data]
    elif source == '百度热搜':
        raw = batch.get('https://top.baidu.com/api/board?platform=pc&tab=realtime')
        baidu = BaiduResponse.model_validate_json(raw)
        items = [Headline(entry.word or entry.query) for card in baidu.data.cards for entry in card.content]
    elif source == '知乎热榜':
        raw = batch.get('https://api.zhihu.com/topstory/hot-list?limit=50')
        zhihu = ZhihuResponse.model_validate_json(raw)
        items = [Headline(entry.target.title) for entry in zhihu.data if entry.target]
    else:
        raise Unavailable('未知榜单')
    rows = headlines(batch, source, items, limit)
    if not rows:
        raise Unavailable('去重后无新增标题')
    return rows


def domestic(batch: Batch, config: CollectorSettings) -> None:
    primary = (('微博热搜', config.weibo), ('头条热榜', config.toutiao))
    backups = (('百度热搜', config.baidu), ('知乎热榜', config.zhihu))

    def contributes(source: str) -> bool:
        before = len(batch.lines)
        batch.run(source, partial(_board, batch, source, config.per_source))
        return len(batch.lines) > before

    # 只补已启用主源的缺口，每个榜单至少贡献一条新标题才算可用。
    needed = 0
    for source, enabled in primary:
        if not enabled:
            batch.omit(source, '已关闭')
        elif not contributes(source):
            needed += 1
    for source, enabled in backups:
        if not needed:
            break
        if not enabled:
            batch.omit(source, '已关闭')
        elif contributes(source):
            needed -= 1
