import logging
import re
import unicodedata
from collections.abc import Callable
from dataclasses import dataclass, field
from datetime import date, datetime
from html import unescape
from zoneinfo import ZoneInfo

import httpx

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

    def get(self, url: str, *, key: str | None = None) -> bytes:
        headers = httpx.Headers([('User-Agent', 'Mozilla/5.0 (compatible; CrystalFortune/1.0)')])
        if key:
            headers['X-QW-Api-Key'] = key
        # 限制解压后大小；禁止将天气凭据转发到重定向目标。
        with self.client.stream('GET', url, headers=headers, timeout=8, follow_redirects=False,
                                auth=None) as response:
            response.raise_for_status()
            content = bytearray()
            for block in response.iter_bytes():
                if len(content) + len(block) > 2_000_000:
                    raise Unavailable('响应过大')
                content.extend(block)
            return bytes(content)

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
