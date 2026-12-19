import logging
import re
import unicodedata
from time import monotonic
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from html import unescape
from typing import TYPE_CHECKING
from zoneinfo import ZoneInfo

import httpx

if TYPE_CHECKING:
    from .hotspots import Hotspot

SHANGHAI = ZoneInfo('Asia/Shanghai')
LOGGER = logging.getLogger(__name__)


def clean(text: str, limit: int = 120) -> str:
    # 只保留单行展示文本，去掉链接、方向控制符和 Markdown 结构符。
    text = unicodedata.normalize('NFKC', unescape(text))
    text = re.sub(r'<[^>]*>|(?:https?://|www\.)\S+', ' ', text, flags=re.I)
    text = ''.join(' ' if unicodedata.category(char).startswith('C') else char for char in text)
    text = re.sub(r'[<>\[\]{}*`_~|#\\&]', ' ', text)
    return ' '.join(text.split())[:limit].strip()


class Unavailable(Exception):
    """仅携带程序内固定的、可安全展示的缺失原因。"""


@dataclass
class Batch:
    day: date
    end: date
    client: httpx.Client
    now: datetime = field(default_factory=lambda: datetime.now(SHANGHAI))
    lines: list[str] = field(default_factory=list)
    missing: list[str] = field(default_factory=list)
    seen: set[str] = field(default_factory=set)
    hotspots: list['Hotspot'] = field(default_factory=list)
    page_attempts: int = 0

    def get(self, url: str, *, key: str | None = None, timeout: float = 8, article: bool = False) -> bytes:
        headers = httpx.Headers([('User-Agent', 'Mozilla/5.0 (compatible; CrystalFortune/1.0)')])
        if key:
            headers['X-QW-Api-Key'] = key
        # 独立构造请求，避免继承客户端的 Cookie、凭据、查询参数及默认鉴权。
        headers['Accept-Encoding'] = 'identity'
        request = httpx.Request('GET', url, headers=headers)
        request.extensions['timeout'] = httpx.Timeout(timeout).as_dict()
        started = monotonic()
        response = self.client.send(request, stream=True, follow_redirects=False, auth=None)
        try:
            response.raise_for_status()
            if article and response.headers.get('content-type', '').split(';')[0].lower().strip() not in (
                    'text/html', 'application/xhtml+xml'):
                raise Unavailable('非新闻网页')
            content = bytearray()
            for block in response.iter_bytes(chunk_size=32_768):
                if article and monotonic() - started > timeout:
                    raise Unavailable('详情读取超时')
                if len(content) + len(block) > 2_000_000:
                    raise Unavailable('响应过大')
                content.extend(block)
            return bytes(content)
        finally:
            response.close()

    def omit(self, source: str, reason: str) -> None:
        self.missing.append(f'{source}（{reason}）')
        LOGGER.info('采集缺失：%s，%s', source, reason)

    def run(self, source: str, fetch: Callable[[], list[str] | None]) -> None:
        # 来源边界隔离第三方解析及网络异常，不记录响应、请求、异常原文。
        try:
            rows = fetch()
            if rows:
                self.lines.extend(rows)
        except Unavailable as exc:
            self.omit(source, str(exc))
        except httpx.TimeoutException:
            self.omit(source, '请求超时')
        except httpx.HTTPStatusError as exc:
            self.omit(source, f'HTTP {exc.response.status_code}')
        except Exception as exc:
            LOGGER.warning('采集失败：%s，异常类型 %s', source, type(exc).__name__)
            self.omit(source, '获取或解析失败')
