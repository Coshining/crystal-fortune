# 每日水晶运势

当前可在本机生成日报。完整范围和部署目标见[自动化规格](docs/水晶运势-自动化规格.md)。

## 本地试跑

安装 [uv](https://docs.astral.sh/uv/)，在仓库根目录运行。首次运行会下载 Python 3.11 和依赖。离线预览使用真实节气与固定示例文案，不访问模型服务，也不进入正式归档。

| 模式 | Windows PowerShell 5.1+ | Linux / macOS |
| --- | --- | --- |
| 离线预览 | `./scripts/daily.ps1 -Preview -Date 2026-12-22` | `bash scripts/daily.sh --preview --date 2026-12-22` |
| 生成今天的日报 | `./scripts/daily.ps1` | `bash scripts/daily.sh` |

正式运行前将 `.env.example` 复制为 `.env`，仅在本机填写 `OPENAI_API_KEY`，也可直接设置同名环境变量。通过 `config.yaml` 指定可信的 OpenAI 兼容接口根地址（含版本前缀）、模型、超时和尝试次数。不要把密钥写进配置文件。

`prompt.txt` 载入整合版提示词和输出结构。真实节气由 `fortune/collectors.py` 计算，`fortune/analyzer.py` 请求模型，`fortune/report.py` 校验并排版。当前热点、天气与星象均标注缺失。正式报告在 `reports/`，示例在 `preview/`，运行日志在 `logs/`。内容校验只覆盖常见违规表达，公开分享前请复核。
