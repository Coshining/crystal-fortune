import os
from pathlib import Path
from typing import Literal

import httpx
import yaml
from dotenv import dotenv_values
from pydantic import BaseModel, ConfigDict, Field, SecretStr, ValidationError


class ConfigurationError(ValueError):
    pass


class ConfigSection(BaseModel):
    model_config = ConfigDict(extra='forbid', str_strip_whitespace=True)


class AISettings(ConfigSection):
    base_url: str
    model: str
    auth: Literal['bearer', 'api-key', 'x-api-key', 'none'] = 'bearer'
    timeout_seconds: float = Field(gt=0, le=300)
    read_timeout_seconds: float | None = Field(default=None, gt=0, le=300)
    attempts: int = Field(ge=1, le=5)
    validation_attempts: int | None = Field(default=None, ge=1, le=5)
    temperature: float | None = Field(default=None, ge=0, le=2)
    max_tokens: int | None = Field(default=None, gt=0)

    def request_timeout(self) -> httpx.Timeout:
        # 旧配置快照只有通用超时；延长读取等待，但不缩短已配置的更长超时。
        read = self.read_timeout_seconds or max(180.0, self.timeout_seconds)
        return httpx.Timeout(self.timeout_seconds, read=read)

    def endpoint(self) -> httpx.URL:
        try:
            url = httpx.URL(self.base_url)
        except httpx.InvalidURL:
            raise ConfigurationError('请检查 config.yaml 的 ai.base_url。') from None
        local_http = url.scheme == 'http' and url.host in ('localhost', '127.0.0.1', '::1')
        if (not url.host or url.userinfo or url.query or url.fragment
                or (url.scheme != 'https' and not local_http)):
            raise ConfigurationError('请使用 HTTPS 或本机 HTTP 地址，不要在地址中填写凭据、查询参数或片段。')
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
    location_id: str = ''
    api_host: str = ''
    longitude: float | None = Field(default=None, ge=-180, le=180)
    latitude: float | None = Field(default=None, ge=-90, le=90)
    forecast: bool = True


class CollectorSettings(ConfigSection):
    domestic: bool = True
    international: bool = True
    weather: bool = True
    astronomy: bool = True
    weibo: bool = True
    toutiao: bool = True
    baidu: bool = True
    zhihu: bool = True
    google_news: bool = True
    bbc: bool = True
    guardian: bool = True
    reddit: bool = True
    region: str = Field(default='US', pattern='^[A-Z]{2}$')
    language: str = Field(default='en', pattern='^[a-z]{2}(?:-[A-Z]{2})?$')
    keywords: tuple[str, ...] = ()
    per_source: int = Field(default=3, ge=1, le=10)
    detail_pages: int = Field(default=3, ge=0, le=6)
    detail_timeout: float = Field(default=4, ge=1, le=8)
    detail_chars: int = Field(default=480, ge=80, le=800)


class PushSettings(ConfigSection):
    serverchan: bool


class ScheduleSettings(ConfigSection):
    timezone: str
    daily: bool
    weekly: bool = False
    monthly: bool = False


class Settings(ConfigSection):
    ai: AISettings
    weather: WeatherSettings | None = None
    collectors: CollectorSettings | None = None
    push: PushSettings | None = None
    schedule: ScheduleSettings | None = None


def load_settings() -> Settings:
    try:
        deployed = os.getenv('REPORT_CONFIG_YAML') if os.getenv('GITHUB_ACTIONS') == 'true' else None
        content = deployed or Path('config.yaml').read_text(encoding='utf-8-sig')
        settings = Settings.model_validate(yaml.safe_load(content))
    except ValidationError as error:
        field = '.'.join(map(str, error.errors(include_input=False)[0]['loc']))
        raise ConfigurationError(f'请检查 config.yaml 的 {field or "根节点"}，模型参数须放在 ai 下。') from None
    except (OSError, UnicodeError, yaml.YAMLError):
        raise ConfigurationError('无法读取 config.yaml，请检查文件及 YAML 格式。') from None
    if not settings.ai.base_url or not settings.ai.model:
        raise ConfigurationError('请在 config.yaml 中填写 ai.base_url 和 ai.model。')
    return settings


def read_secret(name: str) -> SecretStr | None:
    # 仅读取指定密钥，不将 .env 中的其他变量写入进程环境。
    key = os.getenv(name, '').strip()
    if not key:
        key = (dotenv_values('.env', encoding='utf-8-sig', interpolate=False).get(name) or '').strip()
    return SecretStr(key) if key else None
