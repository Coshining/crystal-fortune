import logging
import os
import re
from pathlib import Path

import httpx
from pydantic import BaseModel, SecretStr

from ..settings import load_settings, read_secret


class Receipt(BaseModel):
    code: int


class Payload(BaseModel):
    title: str
    desp: str


def summary(report: Path, base: str) -> Payload:
    text = report.read_text(encoding='utf-8')
    title = text.splitlines()[0].removeprefix('# ')
    table = text.split('\n## 一、简洁清单版\n', 1)[1].split('\n## 二、详细分析版\n', 1)[0]
    lines = []
    for row in table.strip().splitlines()[2:]:
        rank, name, scene, reason = (cell.strip() for cell in row.strip('|').split('|'))
        lines.append(f'{rank}. **{name}** · {scene}：{reason}')
    if not lines:
        raise ValueError('清单为空')
    lines.append(f'[查看详细报告]({base}/{report.name})')
    return Payload(title=title, desp='\n\n'.join(lines))


def send(client: httpx.Client, key: SecretStr, message: Payload) -> None:
    token = key.get_secret_value()
    if not re.fullmatch(r'SCT[0-9A-Za-z_-]+', token):
        raise ValueError('需要 Server酱 Turbo SendKey')
    response = client.post(f'https://sctapi.ftqq.com/{token}.send', data=message.model_dump(), timeout=15)
    response.raise_for_status()
    if Receipt.model_validate_json(response.content).code != 0:
        raise RuntimeError('Server酱拒绝请求')


def notify() -> int:
    push = load_settings().push
    if not push or not push.serverchan:
        logging.info('Server酱已关闭')
        return 0
    reports = sorted(Path('pending').glob('*.md'))
    if not reports:
        logging.info('已归档周期，跳过重复通知')
        return 0
    key = read_secret('SERVERCHAN_SENDKEY')
    if not key:
        logging.error('未配置 SERVERCHAN_SENDKEY，报告已归档')
        return 1
    base = (f"{os.environ['GITHUB_SERVER_URL']}/{os.environ['GITHUB_REPOSITORY']}"
            f"/blob/{os.environ['REPORT_REVISION']}/reports")
    failed = False
    with httpx.Client() as client:
        for report in reports:
            try:
                send(client, key, summary(report, base))
                logging.info('Server酱已接受 %s', report.name)
            except Exception as error:
                # 超时后可能已投递，不自动重试；异常文本可能含 SendKey。
                logging.error('%s 通知失败：%s', report.name, type(error).__name__)
                failed = True
    return int(failed)


if __name__ == '__main__':
    logging.basicConfig(filename='logs/notify.log', encoding='utf-8', level=logging.INFO)
    logging.getLogger('httpx').setLevel(logging.WARNING)
    try:
        raise SystemExit(notify())
    except Exception as error:
        logging.error('推送初始化失败：%s', type(error).__name__)
        raise SystemExit(1) from None
