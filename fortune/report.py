import re
from pathlib import Path
from tempfile import NamedTemporaryFile

from pydantic import BaseModel, ConfigDict, Field, StringConstraints
from typing import Annotated

from .automation.periods import Period
from .collectors import Observations
from .sources.common import SHANGHAI, clean
from .sources.evidence import public_link

Line = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, pattern=r'^[^\r\n|<>]+$')]
Tag = Annotated[str, StringConstraints(pattern=r'^#[^#\s<>]+$')]
NOTICE = '仅供文化与心理层面参考，不构成医疗、投资或决策建议。'


class ReportRuleError(ValueError):
    """仅使用固定的规则提示，不包含模型原文。"""


def _references(facts: Observations) -> list[str]:
    if not facts.hotspots:
        return []
    lines = ['', '### 热点来源与证据', '']
    for item in facts.hotspots:
        title = clean(item.title)
        link = public_link(item.source, title, item.url)
        label = f'[{title}]({link.url})' if link.url else title
        stamp = item.time.astimezone(SHANGHAI).strftime('%Y-%m-%d %H:%M')
        lines.append(f'- 【{item.ref}】{item.source} · {item.time_kind} {stamp} 北京时间 · '
                     f'{link.kind} · {item.evidence}：{label}')
    return lines


class Recommendation(BaseModel):
    model_config = ConfigDict(extra='forbid')
    name: Line
    scene: Line
    reason: Line
    identity: Line
    symbolism: Line = Field(pattern='常被联想为')
    wear: Line
    care: Line


class Report(BaseModel):
    model_config = ConfigDict(extra='forbid')
    recommendations: list[Recommendation]
    overview: Line
    basis: Line
    caution: Line
    title: Line = Field(max_length=20)
    body: str = Field(min_length=150, max_length=300)
    tags: list[Tag] = Field(min_length=5, max_length=8)

    def check(self, knowledge: str, facts: Observations) -> None:
        # 从同一份知识库提取标准名，避免单独维护一份容易过期的名单。
        library = knowledge.split('### 1. 水晶属性库', 1)[1].split('### 2.', 1)[0]
        rows = re.findall(r'^\| ([^|]+?) \||^- ([^：]+)：', library, re.MULTILINE)
        allowed = {part.strip() for row in rows for cell in row if cell
                   for part in cell.split('（')[0].split('/') if part.strip() != '水晶'}
        names = {item.name for item in self.recommendations}
        if not names <= allowed or len(names) != len(self.recommendations):
            raise ReportRuleError('品种重复或未收录，请使用不重复的知识库标准名称')
        if not all(name in self.body for name in names):
            raise ReportRuleError('文案未包含全部推荐品种，请在 body 中逐一写出推荐原名')
        if re.search(r'包治|治病|治愈疾病|转运|改命|招财|防辐射|助眠|替代治疗|保证收益|一定会|://|www\.|[<>]|\]\s*[(\[:]'
                     r'|[a-z0-9-]+(?:\.[a-z0-9-]+)*\.(?:com|org|net|cn|uk|io|news|info|gov|edu)(?![a-z])',
                     self.model_dump_json(), re.I):
            raise ReportRuleError('文案超出发布边界，请避开功效词（含否定引用）、绝对承诺、网址和尖括号')

        available = {item.ref for item in facts.hotspots}
        citation = re.compile(r'【(H[^【】]*)】', re.I)
        if not set(citation.findall(self.model_dump_json())) <= available:
            raise ReportRuleError('热点引用编号无效，请删除虚构编号，仅用本次 hotspots 的 ref，按【编号】逐个引用')
        if available and not citation.search(self.basis):
            raise ReportRuleError('basis 缺少热点引用，请在对应依据句末用【编号】标注本次 hotspots 中的真实 ref')

    def markdown(self, facts: Observations, period: Period) -> str:
        lines = [f'# {period.title}', '',
                 f'节气：{facts.solar_term}（{facts.term_start} 起，sxtwl）',
                 '', '来源与观测：', '', *(f'- {line}' for line in facts.sources),
                 '', '缺失项：' + ('、'.join(facts.missing) or '无'), '',
                 '## 一、简洁清单版', '', '| 优先级 | 水晶 | 适用场景 | 一句话理由 |',
                 '|---|---|---|---|']
        for rank, item in enumerate(self.recommendations, 1):
            lines.append(f'| {rank} | {item.name} | {item.scene} | {item.reason} |')
        lines.extend(['', '## 二、详细分析版', '', f'本期能量总览（文化语境）：{self.overview}',
                      '', f'推导依据：{self.basis}', *_references(facts)])
        for item in self.recommendations:
            lines.extend(['', f'### {item.name} · {item.scene}', '', f'{item.identity}。{item.symbolism}',
                          '', f'佩戴：{item.wear}', '', f'保养：{item.care}'])
        lines.extend(['', f'避雷提示：{self.caution}', '', f'免责声明：{NOTICE}', '',
                      '## 三、小红书文案版', '', f'### {self.title}', '', self.body, '', ' '.join(self.tags), ''])
        return '\n'.join(lines)


class Daily(Report):
    recommendations: list[Recommendation] = Field(min_length=1, max_length=3)


class Extended(Report):
    recommendations: list[Recommendation] = Field(min_length=3, max_length=5)


def save(folder: Path, period: Period, content: str) -> Path:
    folder.mkdir(parents=True, exist_ok=True)
    target = folder / f'{period.start}-{period.kind}.md'
    # 校验完再同目录原子替换，失败时保留上一次报告。
    with NamedTemporaryFile('w', dir=folder, encoding='utf-8', delete=False) as temp:
        temp.write(content)
    Path(temp.name).replace(target)
    return target
