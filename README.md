# 每日水晶运势

本地生成或通过 GitHub Actions 归档佩戴建议。完整范围见[自动化规格](docs/水晶运势-自动化规格.md)。

## Fork 后手动归档

1. Fork 仓库，在默认分支配置下文的模型和采集选项。托管运行器需要能访问服务，不能使用你电脑的回环地址。
2. 在 Settings → Secrets and variables → Actions 添加 `AI_API_KEY`；使用和风天气时，在和风天气控制台创建项目和 API KEY，设置 `QWEATHER_API_KEY`。不要提交 `.env`。
3. 在 Actions 启用工作流，选择「水晶佩戴报告」→ Run workflow，使用默认分支。日期留空取北京时间今天，补跑填写 `YYYY-MM-DD`。历史报告只应使用目标周期的可用资料。
4. 查看 `reports/起始日期-daily.md`。相同键更新原文件，无内容变化不提交。只有归档任务申请 `contents: write`，仓库策略和分支规则须允许 Actions 写入。提交冲突时重新运行完整工作流，不会强推。

生成与归档的文件日志作为制品保留 30 天。公开仓库的报告和来源也会公开，私有仓库需登录并具备读取权限。

## Server酱个人微信

在 [Server酱 Turbo](https://sct.ftqq.com/) 登录并绑定微信，按后台提示启用微信通道，把以 `SCT` 开头的 SendKey 保存为 Actions Secret `SERVERCHAN_SENDKEY`，再把 `config.yaml` 的 `push.serverchan` 设为 `true`。关闭或省略 `push` 只归档。建议首次用未归档的日期试跑。

只在首次成功提交该周期后发送清单和固定到该次提交的报告链接。本地运行不推送。重跑只更新报告，即使上次关闭推送或发送失败也不会自动补发，避免超时后重复通知；失败时查看 `notify.log`，可手动分享报告链接。

## 北京时间调度

默认分支每天北京时间 17:00（同日 UTC 09:00，`0 9 * * *`）触发，以实际运行的上海日期计算，可能延迟。Fork 后需启用定时工作流。`schedule.timezone` 固定为 `Asia/Shanghai`，`schedule.daily` 控制日报。省略整个 `schedule` 只自动生成日报。手动指定周期不受开关限制。工作流串行执行，若短时间提交多次，GitHub 可能替换尚在排队的运行。

`schedule.weekly` 启用后每周一增加周报。选择 `weekly`，传入周内任一天，归档为 `reports/周一日期-weekly.md`，覆盖周一至周日。

`schedule.monthly` 启用后每月 1 日增加月报。选择 `monthly`，传入月内任一天，归档为 `reports/月初日期-monthly.md`，覆盖整月。配置 `schedule` 时同时填写时区和三个布尔开关。周一恰逢月首会分别生成、归档和通知，失败周期可单独补跑。每份报告单独调用模型。

## 本地试跑

安装 [uv](https://docs.astral.sh/uv/)，按下方说明配置模型服务后，在仓库根目录运行。首次运行会下载 Python 3.11 和依赖。每次生成日报都会调用配置的模型。

| 模式 | Windows PowerShell 5.1+ | Linux / macOS |
| --- | --- | --- |
| 生成今天的日报 | `./scripts/daily.ps1` | `bash scripts/daily.sh` |
| 指定日期 | `./scripts/daily.ps1 -Date 2026-12-22` | `bash scripts/daily.sh --date 2026-12-22` |
| 指定周 | `./scripts/daily.ps1 -Period weekly -Date 2027-01-01` | `bash scripts/daily.sh --period weekly --date 2027-01-01` |
| 指定月 | `./scripts/daily.ps1 -Period monthly -Date 2028-02-29` | `bash scripts/daily.sh --period monthly --date 2028-02-29` |
| 按开关运行 | `./scripts/daily.ps1 -Period auto` | `bash scripts/daily.sh --period auto` |

## 自定义模型服务

支持提供 **OpenAI Chat Completions 兼容接口**的云模型、代理网关和本地服务。无需 OpenAI 账号。

1. 在 `config.yaml` 的 `ai` 节点填写 `base_url`、`model` 和 `auth`。例如使用通义千问的兼容接口：

```yaml
ai:
  base_url: https://dashscope.aliyuncs.com/compatible-mode/v1
  model: qwen-plus
  auth: bearer
  timeout_seconds: 90
  attempts: 3
```

2. 本地复制 `.env.example` 为 `.env`，仅填写密钥。非空系统环境变量 `AI_API_KEY` 优先于本地密钥。CI 使用同名 GitHub Secret。更换服务商时请同步更换密钥。

```dotenv
AI_API_KEY=替换为该服务的密钥
```

使用本机 Ollama 时，先安装并启动对应模型，然后在 `ai` 下设置 `base_url: http://127.0.0.1:11434/v1`、`model: qwen3:8b`、`auth: none`。免密模式不读取密钥。

- 地址保留服务商要求的版本路径，程序自动追加 `/chat/completions`。也可直接填写以该路径结尾的完整地址。远程服务使用 HTTPS，本机回环地址可用 HTTP。
- 默认 `bearer` 发送 `Authorization: Bearer …`。`api-key` 或 `x-api-key` 直接使用相应的请求头；`none` 不发送任何密钥。更换服务商时请一起更换密钥。
- 迁移旧配置：将原顶层模型参数或环境变量 `AI_BASE_URL`、`AI_MODEL`、`AI_AUTH` 的值移入 `config.yaml` 的 `ai` 节点，并将 `OPENAI_API_KEY` 改名为 `AI_API_KEY`。旧变量不再生效，程序不会自动选择服务商。
- 超时、尝试次数和可选的 `temperature`、`max_tokens` 在 `config.yaml` 设置。未配置的可选参数不发送。模型需能容纳整合提示词，并在非流式 `choices[0].message.content` 中返回符合约定的 JSON。只提供其他原生协议的服务需开启兼容模式。

`prompt.txt` 载入整合版提示词和输出结构。`fortune/collectors.py` 提供观测和缺失项，`fortune/analyzer.py` 请求模型，`fortune/report.py` 校验并排版。报告在 `reports/`，运行日志在 `logs/`。内容校验只覆盖常见违规表达，公开分享前请复核。
