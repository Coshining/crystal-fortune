import json
import logging
import re
import time
from contextlib import suppress
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from uuid import uuid4

from pydantic import BaseModel, SecretStr

from ..collectors import Observations
from ..settings import read_secret
from ..sources.evidence import public_link
from .periods import Period

ROOT = Path('logs/ai')
MASK = '[已脱敏]'
_PRIVATE = re.compile(
    r'<(think|thinking|reasoning|analysis)\b[^>]*>.*?(?:</\1\s*>|\Z)', re.I | re.S
)
_CREDENTIAL = re.compile(
    r'''(?:[a-z][a-z0-9+.-]*://|\b(?:localhost|(?:\d{1,3}\.){3}\d{1,3})\b)[^\s<>"'\\]*|'''
    r'''\b(?:bearer|basic)\s+[^\s,;"'\\]+|'''
    r'''\b(?:sk-[\w-]{8,}|SCT\d+T[\w-]+|gh[pousr]_[\w-]+)''', re.I
)
_FIELD = re.compile(
    r'''((?:api[_-]?key|sendkey|token|secret|password|authorization|cookie|webhook|\bkey|'''
    r'''reasoning(?:_content)?|thinking)["']?\s*[:=]\s*)'''
    r'''("(?:[^"\\]|\\.)*"|'[^'\r\n]*'|[^\s,;}&"']+)''', re.I
)


class ModelInput(BaseModel):
    model: str
    system: str
    user: str
    temperature: float | None
    max_tokens: int | None


class ModelOutput(BaseModel):
    status: Literal['success', 'rejected', 'error']
    http_status: int | None
    reason: str | None
    elapsed_ms: int
    content: str | None


def clean_expired(logs: Path) -> None:
    # 按实际写入时间清理；今天补跑的历史报告也应保留 30 天。
    cutoff = time.time() - 30 * 86400
    try:
        for old in logs.glob('daily*.log*'):
            if old.is_file() and old.stat().st_mtime < cutoff:
                old.unlink()
        root = logs / 'ai'
        if not root.exists() or root.resolve() != logs.resolve() / 'ai':
            return
        for folder in sorted(root.rglob('*'), reverse=True):
            if folder.is_symlink() or not folder.resolve().is_relative_to(root.resolve()):
                continue
            if folder.is_dir():
                with suppress(OSError):
                    folder.rmdir()
            elif folder.name in ('input.json', 'output.json') and folder.stat().st_mtime < cutoff:
                folder.unlink()
    except OSError:
        logging.warning('过期日志清理未完成，请检查日志目录权限')


class AIArchive:
    def __init__(self, period: Period, key: SecretStr | None):
        stamp = datetime.now(timezone.utc).strftime('%Y%m%dT%H%M%SZ')
        self.folder = ROOT / period.kind / str(period.start) / f'{stamp}-{uuid4().hex}'
        names = ('AI_API_KEY', 'QWEATHER_API_KEY', 'SERVERCHAN_SENDKEY')
        secrets = [key, *(read_secret(name) for name in names)]
        values = {item.get_secret_value() for item in secrets if item}
        escaped = {json.dumps(value, ensure_ascii=False)[1:-1] for value in values}
        self._values = sorted(values | escaped, key=len, reverse=True)

    def redact(self, value: str) -> str:
        for secret in self._values:
            value = value.replace(secret, MASK)
        value = _PRIVATE.sub(MASK, value)
        value = _CREDENTIAL.sub(MASK, value)

        def mask_field(match: re.Match[str]) -> str:
            quote = match[2][0] if match[2][0] in ('"', "'") else ''
            return f'{match[1]}{quote}{MASK}{quote}'

        return _FIELD.sub(mask_field, value)

    def redact_user(self, content: str, facts: Observations) -> str:
        # 按独立 JSON 字符串脱敏，避免引号、反斜杠或跨字段匹配破坏结构。
        safe_links = {item.url for item in facts.hotspots if item.url
                      and public_link(item.source, item.title, item.url).url == item.url
                      and not any(secret in item.url for secret in self._values)}

        def redact_string(match: re.Match[str]) -> str:
            if match[2]:
                return match[0]
            text: str = json.loads(match[1])
            if text in safe_links:
                return match[0]
            return json.dumps(self.redact(text), ensure_ascii=False)

        return re.sub(r'("(?:[^"\\]|\\.)*")(\s*:)?', redact_string, content)

    def write(self, attempt: int, record: ModelInput | ModelOutput) -> None:
        folder = self.folder / f'attempt-{attempt:02d}'
        name = 'input.json' if isinstance(record, ModelInput) else 'output.json'
        try:
            folder.mkdir(mode=0o700, parents=True, exist_ok=True)
            with (folder / name).open('x', encoding='utf-8') as stream:
                stream.write(record.model_dump_json(indent=2))
        except (OSError, ValueError):
            logging.warning('AI 归档写入失败：%s，请检查日志目录', name)
