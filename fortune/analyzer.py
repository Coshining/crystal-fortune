import json
import logging
import time
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel, Field, SecretStr

from .collectors import Observations
from .automation.periods import Period
from .report import Daily, Extended, Report, ReportRuleError
from .settings import AISettings


class Message(BaseModel):
    role: Literal['system', 'user', 'assistant']
    content: str


class Request(BaseModel):
    model: str
    messages: list[Message]
    temperature: float | None = None
    max_tokens: int | None = None


class Choice(BaseModel):
    message: Message


class Completion(BaseModel):
    choices: list[Choice] = Field(min_length=1)


def analyze(facts: Observations, settings: AISettings, key: SecretStr | None,
            client: httpx.Client, period: Period) -> Report:
    endpoint = settings.endpoint()
    headers = settings.headers(key)
    knowledge = Path('docs/水晶运势-每日分析提示词-整合版.md').read_text(encoding='utf-8')
    template = Path('prompt.txt').read_text(encoding='utf-8-sig')
    output = Daily if period.kind == 'daily' else Extended
    schema = json.dumps(output.model_json_schema(), ensure_ascii=False)
    template = template.replace('{{周期}}', period.title)
    prompt = template.replace('{{整合版}}', knowledge).replace('{{输出结构}}', schema)
    # 采集内容只进入用户数据消息，不插入系统指令。
    request = Request(model=settings.model, temperature=settings.temperature, max_tokens=settings.max_tokens,
                      messages=[Message(role='system', content=prompt),
                                Message(role='user', content=facts.model_dump_json())])
    for attempt in range(1, settings.attempts + 1):
        logging.info('正在分析，第 %d 次尝试', attempt)
        payload = request.model_dump_json(exclude_none=True).encode()
        try:
            response = client.post(endpoint, headers=headers, content=payload, timeout=settings.timeout_seconds)
            response.raise_for_status()
            result = Completion.model_validate_json(response.content)
            content = result.choices[0].message.content.strip()
            if content.startswith('```') and content.endswith('```'):
                content = content[3:-3].removeprefix('json').strip()
            report = output.model_validate_json(content)
            report.check(knowledge)
            return report
        except httpx.HTTPStatusError as error:
            status = error.response.status_code
            logging.warning('模型服务状态码 %d', status)
            if status < 500 and status not in (408, 429):
                raise
        except ReportRuleError as error:
            logging.warning('分析第 %d 次未通过：%s', attempt, error)
            request.messages[0].content = f'{prompt}\n上次输出未通过校验：{error}。请重新生成完整 JSON。'
        except (ValueError, httpx.TransportError) as error:
            # 错误消息可能包含原始内容，日志仅记录类型。
            logging.warning('分析第 %d 次未通过：%s', attempt, type(error).__name__)
        if attempt < settings.attempts:
            logging.info('即将自动重试')
            time.sleep(2 ** (attempt - 1))
    raise RuntimeError('模型分析未通过')
