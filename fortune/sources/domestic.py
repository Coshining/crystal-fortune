from functools import partial

from pydantic import BaseModel, Field

from ..settings import CollectorSettings
from .common import Batch, Unavailable
from .hotspots import Headline, collect_source, headlines


class WeiboItem(BaseModel):
    word: str = ''
    description: str | None = None
    is_ad: bool = False


class WeiboBoard(BaseModel):
    realtime: list[WeiboItem]


class WeiboResponse(BaseModel):
    data: WeiboBoard


class ToutiaoItem(BaseModel):
    title: str = Field(default='', alias='Title')
    url: str | None = Field(default=None, alias='Url')
    summary: str | None = Field(default=None, alias='Abstract')


class ToutiaoResponse(BaseModel):
    data: list[ToutiaoItem]


class BaiduItem(BaseModel):
    word: str = ''
    query: str = ''
    desc: str | None = None


class BaiduCard(BaseModel):
    content: list[BaiduItem] = Field(default_factory=list)


class BaiduBoard(BaseModel):
    cards: list[BaiduCard]


class BaiduResponse(BaseModel):
    data: BaiduBoard


class ZhihuQuestion(BaseModel):
    title: str = ''
    id: int | str | None = None
    excerpt: str | None = None


class ZhihuItem(BaseModel):
    target: ZhihuQuestion | None = None


class ZhihuResponse(BaseModel):
    data: list[ZhihuItem]


def _board(batch: Batch, source: str, config: CollectorSettings) -> None:
    if source == '微博热搜':
        raw = batch.get('https://weibo.com/ajax/side/hotSearch')
        weibo = WeiboResponse.model_validate_json(raw)
        items = [Headline(entry.word, summary=entry.description or '')
                 for entry in weibo.data.realtime if not entry.is_ad]
    elif source == '头条热榜':
        raw = batch.get('https://www.toutiao.com/hot-event/hot-board/?origin=toutiao_pc')
        toutiao = ToutiaoResponse.model_validate_json(raw)
        items = [Headline(entry.title, entry.url or '', entry.summary or '') for entry in toutiao.data]
    elif source == '百度热搜':
        raw = batch.get('https://top.baidu.com/api/board?platform=pc&tab=realtime')
        baidu = BaiduResponse.model_validate_json(raw)
        items = [Headline(entry.word or entry.query, summary=entry.desc or '')
                 for card in baidu.data.cards for entry in card.content]
    elif source == '知乎热榜':
        raw = batch.get('https://api.zhihu.com/topstory/hot-list?limit=50')
        zhihu = ZhihuResponse.model_validate_json(raw)
        items = [Headline(entry.target.title, f'https://www.zhihu.com/question/{entry.target.id}',
                          entry.target.excerpt or '') for entry in zhihu.data if entry.target]
    else:
        raise Unavailable('未知榜单')
    headlines(batch, source, items, config)


def domestic(batch: Batch, config: CollectorSettings) -> None:
    primary = (('微博热搜', config.weibo), ('头条热榜', config.toutiao))
    backups = (('百度热搜', config.baidu), ('知乎热榜', config.zhihu))

    def contributes(source: str) -> bool:
        return collect_source(batch, source, partial(_board, batch, source, config))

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
