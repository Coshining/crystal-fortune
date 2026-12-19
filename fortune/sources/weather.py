import re
from datetime import date, timedelta
from functools import partial
from urllib.parse import urlencode

from pydantic import AwareDatetime, BaseModel, Field, SecretStr

from ..settings import WeatherSettings, read_secret
from .common import SHANGHAI, Batch, Unavailable, clean

HOST_SUFFIX = '.qweatherapi.com'


def _validate_api_host(value: str) -> None:
    if not value:
        raise Unavailable('未填写 weather.api_host，请从和风天气控制台「设置」复制 API Host')
    if not value.isascii():
        raise Unavailable('weather.api_host 仅接受英文域名，请检查全角符号')
    host = value.lower()
    if re.fullmatch(r'[a-z0-9]{10}\.[a-z]{2}', host):
        raise Unavailable('weather.api_host 可能只填了前缀，请从控制台「设置」复制含 .qweatherapi.com 的完整 API Host')
    if not host.endswith(HOST_SUFFIX) or len(host) > 253:
        raise Unavailable('请复制以 .qweatherapi.com 结尾的完整 API Host，不含协议、路径或端口')
    labels = host.removesuffix(HOST_SUFFIX).split('.')
    if not all(re.fullmatch(r'[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?', label) for label in labels):
        raise Unavailable('weather.api_host 格式错误，请核对控制台中的完整 API Host')


class Current(BaseModel):
    obsTime: AwareDatetime
    temp: float = Field(ge=-100, le=80)
    humidity: int = Field(ge=0, le=100)
    text: str


class Observation(BaseModel):
    code: str
    now: Current | None = None


class Daily(BaseModel):
    fxDate: date
    tempMin: float = Field(ge=-100, le=80)
    tempMax: float = Field(ge=-100, le=80)
    humidity: int = Field(ge=0, le=100)
    textDay: str


class Forecast(BaseModel):
    code: str
    updateTime: AwareDatetime | None = None
    daily: list[Daily] = Field(default_factory=list)


def _location(config: WeatherSettings) -> str:
    if config.longitude is not None and config.latitude is not None:
        return f'{config.longitude:.2f},{config.latitude:.2f}'
    if config.longitude is None and config.latitude is None and config.location_id:
        return config.location_id
    raise Unavailable('需提供 LocationID 或完整经纬度')


def _request(batch: Batch, config: WeatherSettings, key: SecretStr, period: str) -> bytes:
    query = urlencode([('location', _location(config)), ('lang', 'zh'), ('unit', 'm')])
    url = f'https://{config.api_host}/v7/weather/{period}?{query}'
    return batch.get(url, key=key.get_secret_value())


def _current(batch: Batch, config: WeatherSettings, key: SecretStr) -> list[str]:
    result = Observation.model_validate_json(_request(batch, config, key, 'now'))
    if result.code != '200' or not result.now:
        raise Unavailable('无有效实况')
    now = result.now
    stamp = now.obsTime.astimezone(SHANGHAI)
    if stamp.date() != batch.day or stamp > batch.now + timedelta(minutes=5):
        raise Unavailable('观测时间与报告不符')
    text = clean(now.text, 24)
    if not text:
        raise Unavailable('天气现象缺失')
    return [f'和风天气实况 {clean(config.city)}（{stamp:%Y-%m-%d %H:%M} 北京时间）'
            f'{text}，{now.temp:g}℃，湿度 {now.humidity}%']


def _forecast(batch: Batch, config: WeatherSettings, key: SecretStr) -> list[str]:
    result = Forecast.model_validate_json(_request(batch, config, key, '7d'))
    if result.code != '200' or not result.updateTime:
        raise Unavailable('无有效预报')
    issued = result.updateTime.astimezone(SHANGHAI)
    if not batch.now - timedelta(days=1) <= issued <= batch.now + timedelta(minutes=5):
        raise Unavailable('预报发布时间异常')
    lines: list[str] = []
    covered: set[date] = set()
    horizon = min(batch.end, batch.day + timedelta(days=6))
    for item in result.daily:
        if not batch.day <= item.fxDate <= horizon or item.fxDate in covered:
            continue
        text = clean(item.textDay, 24)
        if not text or item.tempMin > item.tempMax:
            continue
        covered.add(item.fxDate)
        lines.append(f'和风天气预报 {clean(config.city)} {item.fxDate}（{issued:%Y-%m-%d %H:%M} 北京时间更新）'
                     f'白天{text}，{item.tempMin:g}～{item.tempMax:g}℃，湿度 {item.humidity}%')
    if not covered:
        raise Unavailable('无周期内预报')
    if len(covered) < (batch.end - batch.day).days + 1:
        batch.omit('和风天气预报', f'仅覆盖列出的 {len(covered)} 天，其他日期无预报')
    return lines


def weather(batch: Batch, config: WeatherSettings | None) -> None:
    if not config:
        raise Unavailable('未配置 weather，请填写专属 API Host 和位置')
    _validate_api_host(config.api_host)
    key = read_secret('QWEATHER_API_KEY')
    if not key:
        raise Unavailable('未配置和风天气密钥')
    batch.run('和风天气实况', partial(_current, batch, config, key))
    if batch.end > batch.day:
        if config.forecast:
            batch.run('和风天气预报', partial(_forecast, batch, config, key))
        else:
            batch.omit('和风天气预报', '已关闭')
