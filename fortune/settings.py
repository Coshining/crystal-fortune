import os
from ipaddress import IPv4Address, IPv4Network
from pathlib import Path
from typing import Literal

import httpx
import yaml
from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError


PRIVATE_NETWORKS = tuple(IPv4Network(cidr) for cidr in ('10.0.0.0/8', '172.16.0.0/12', '192.168.0.0/16'))


class ConfigurationError(ValueError):
    pass


class ConfigSection(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class AISettings(ConfigSection):
    base_url: str
    model: str
    auth: Literal['bearer', 'api-key', 'x-api-key', 'none'] = 'bearer'
    allow_private_http: bool = Field(default=False, strict=True)
    timeout_seconds: float = Field(gt=0, le=300)
    attempts: int = Field(ge=1, le=5)
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, gt=0)

    def endpoint(self) -> httpx.URL:
        try:
            url = httpx.URL(self.base_url)
        except httpx.InvalidURL:
            raise ConfigurationError('请检查 config.yaml 的 ai.base_url。') from None
        if not url.host or url.scheme not in ('https', 'http'):
            raise ConfigurationError('ai.base_url 需要包含 https:// 或 http:// 和主机地址。')
        if url.userinfo or url.query or url.fragment:
            raise ConfigurationError('ai.base_url 不能包含凭据、查询参数或片段。')
        if url.scheme == 'http' and url.host not in ('localhost', '127.0.0.1', '::1'):
            try:
                address = IPv4Address(url.host)
            except ValueError:
                raise ConfigurationError('非本机域名或 IPv6 地址请使用 HTTPS。') from None
            if not any(address in network for network in PRIVATE_NETWORKS):
                raise ConfigurationError('非私网 IPv4 地址请使用 HTTPS。')
            if not self.allow_private_http:
                raise ConfigurationError('局域网 HTTP 会明文传输密钥和内容。请使用 HTTPS，或在可信内网将 config.yaml 的 ai.allow_private_http 设为 true。')
        path = url.path.rstrip('/')
        if not path.endswith('/chat/completions'):
            path += '/chat/completions'
        return url.copy_with(path=path)

    def headers(self, key: SecretStr | None) -> httpx.Headers:
        headers = httpx.Headers([('Content-Type', 'application/json')])
        if self.auth == 'none':
            return headers
        if not key:
            raise ConfigurationError('请配置 AI_API_KEY；免密服务请在 config.yaml 中将 ai.auth 设为 none。')
        if self.auth == 'bearer':
            headers['Authorization'] = 'Bearer ' + key.get_secret_value()
        else:
            headers[self.auth] = key.get_secret_value()
        return headers


class WeatherSettings(ConfigSection):
    city: str
    location_id: str


class CollectorSettings(ConfigSection):
    domestic: bool
    international: bool
    weather: bool
    astronomy: bool


class PushSettings(ConfigSection):
    serverchan: bool


class ScheduleSettings(ConfigSection):
    timezone: str
    daily: bool
    weekly: bool
    monthly: bool


class Settings(ConfigSection):
    ai: AISettings
    weather: WeatherSettings | None = None
    collectors: CollectorSettings | None = None
    push: PushSettings | None = None
    schedule: ScheduleSettings | None = None


def load_settings() -> tuple[AISettings, SecretStr | None]:
    try:
        content = Path('config.yaml').read_text(encoding='utf-8-sig')
        ai = Settings.model_validate(yaml.safe_load(content)).ai
    except ValidationError as error:
        field = '.'.join(map(str, error.errors(include_input=False)[0]['loc']))
        raise ConfigurationError(f'请检查 config.yaml 的 {field or "根节点"}，模型参数须放在 ai 下。') from None
    except (OSError, UnicodeError, yaml.YAMLError):
        raise ConfigurationError('无法读取 config.yaml，请检查文件及 YAML 格式。') from None
    if not ai.base_url or not ai.model:
        raise ConfigurationError('请在 config.yaml 中填写 ai.base_url 和 ai.model。')
    if ai.auth == 'none':
        return ai, None

    # 仅读取指定密钥，不将 .env 中的其他变量写入进程环境。
    key = os.getenv('AI_API_KEY', '').strip()
    if not key:
        key = (dotenv_values('.env', encoding='utf-8-sig', interpolate=False).get('AI_API_KEY') or '').strip()
    return ai, SecretStr(key) if key else None
