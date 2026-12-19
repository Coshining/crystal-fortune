import json
import logging
import time
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel, ConfigDict, Field, SecretStr

from .collectors import Observations
from .report import Daily


class Settings(BaseModel):
    model_config = ConfigDict(extra='forbid')
    base_url: str = Field(pattern=r'^https://[^\s?#@]+$')
    model: str = Field(min_length=1)
    timeout_seconds: float = Field(gt=0, le=300)
    attempts: int = Field(ge=1, le=5)


class Message(BaseModel):
    role: Literal['system', 'user', 'assistant']
    content: str


class Request(BaseModel):
    model: str
    messages: list[Message]


class Choice(BaseModel):
    message: Message


class Completion(BaseModel):
    choices: list[Choice] = Field(min_length=1)


def analyze(facts: Observations, settings: Settings, key: SecretStr, client: httpx.Client) -> Daily:
    knowledge = Path('docs/水晶运势-每日分析提示词-整合版.md').read_text(encoding='utf-8')
    template = Path('prompt.txt').read_text(encoding='utf-8-sig')
    schema = json.dumps(Daily.model_json_schema(), ensure_ascii=False)
    prompt = template.replace('{{整合版}}', knowledge).replace('{{输出结构}}', schema)
    # 采集内容只进入用户数据消息，不插入系统指令。
    request = Request(model=settings.model, messages=[Message(role='system', content=prompt),
                      Message(role='user', content=facts.model_dump_json())])
    headers = httpx.Headers([('Authorization', 'Bearer ' + key.get_secret_value()),
                             ('Content-Type', 'application/json')])
    for attempt in range(1, settings.attempts + 1):
        try:
            response = client.post(settings.base_url.rstrip('/') + '/chat/completions', headers=headers,
                                   content=request.model_dump_json().encode(), timeout=settings.timeout_seconds)
            response.raise_for_status()
            result = Completion.model_validate_json(response.content)
            report = Daily.model_validate_json(result.choices[0].message.content)
            report.check(knowledge)
            return report
        except httpx.HTTPStatusError as error:
            status = error.response.status_code
            logging.warning('模型服务状态码 %d', status)
            if status < 500 and status not in (408, 429):
                raise
        except (ValueError, httpx.TransportError) as error:
            # 错误消息可能包含原始内容，日志仅记录类型。
            logging.warning('分析第 %d 次未通过：%s', attempt, type(error).__name__)
        if attempt < settings.attempts:
            time.sleep(2 ** (attempt - 1))
    raise RuntimeError('模型分析未通过')
