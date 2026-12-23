import json
import logging
import time
from pathlib import Path
from typing import Literal

import httpx
from pydantic import BaseModel, Field, SecretStr, ValidationError

from .collectors import Observations
from .automation.ai_logs import AIArchive, ModelInput, ModelOutput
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
    timeout = settings.request_timeout()
    logging.info('AI 响应读取超时：%g 秒', timeout.read)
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
    archive = AIArchive(period, key)
    logging.info('AI 归档目录：%s', archive.folder)
    # 每份报告独立计数，不在收到响应或修正文案时重置网络重试次数。
    validation_limit = settings.validation_attempts or settings.attempts
    max_requests = settings.attempts + validation_limit - 1
    service_failures = rejections = 0
    for attempt in range(1, max_requests + 1):
        logging.info('正在分析，第 %d 次请求，最多 %d 次', attempt, max_requests)
        payload = request.model_dump_json(exclude_none=True).encode()
        # 仅从本次实际消息取值，重试时系统提示可能已变化。
        archive.write(attempt, ModelInput(
            model=archive.redact(request.model), system=archive.redact(request.messages[0].content),
            user=archive.redact_user(request.messages[1].content, facts), temperature=request.temperature,
            max_tokens=request.max_tokens,
        ))
        started = time.monotonic()
        status = None
        answer = None
        reason: str | None = '分析意外中断'
        outcome: Literal['success', 'rejected', 'error'] = 'error'
        try:
            response = client.post(endpoint, headers=headers, content=payload, timeout=timeout)
            status = response.status_code
            response.raise_for_status()
            result = Completion.model_validate_json(response.content)
            answer = result.choices[0].message.content
            content = answer.strip()
            if content.startswith('```') and content.endswith('```'):
                content = content[3:-3].removeprefix('json').strip()
            report = output.model_validate_json(content)
            report.check(knowledge, facts)
            outcome, reason = 'success', None
            return report
        except httpx.HTTPStatusError as error:
            status = error.response.status_code
            reason = f'模型服务 HTTP {status}'
            if status < 500 and status not in (408, 429):
                raise
        except ReportRuleError as error:
            outcome, reason = 'rejected', str(error)
        except ValidationError as error:
            # 错误位置可能含模型自定义字段，限用框架的错误代码。
            code = error.errors(include_input=False, include_context=False)[0]['type']
            if answer is None:
                reason = f'服务响应结构错误（{code}）'
            else:
                outcome, reason = 'rejected', f'回答格式错误（{code}）'
        except httpx.TimeoutException:
            reason = '模型请求超时'
        except httpx.TransportError:
            reason = '模型网络传输失败'
        except ValueError:
            reason = '模型返回值无效'
        finally:
            elapsed = round((time.monotonic() - started) * 1000)
            archive.write(attempt, ModelOutput(
                status=outcome, http_status=status, elapsed_ms=elapsed, reason=reason,
                content=archive.redact(answer) if answer is not None else None,
            ))
            if reason:
                logging.warning('分析第 %d 次未通过：%s，耗时 %d 毫秒', attempt, reason, elapsed)
            else:
                logging.info('分析校验通过，耗时 %d 毫秒', elapsed)
        if outcome == 'rejected':
            rejections += 1
            if rejections >= validation_limit:
                logging.error('文案校验已达上限 %d 次', validation_limit)
                break
            request.messages[0].content = f'{prompt}\n上次输出未通过校验：{reason}。请修正后重新生成完整 JSON。'
            delay = 2 ** (rejections - 1)
            logging.info('%d 秒后请求文案修正', delay)
        else:
            service_failures += 1
            if service_failures >= settings.attempts:
                logging.error('模型服务失败已达上限 %d 次', settings.attempts)
                break
            delay = 2 ** (service_failures - 1)
            logging.info('%d 秒后重试模型服务', delay)
        time.sleep(delay)
    raise RuntimeError('模型分析未通过')
