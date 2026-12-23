# 每日水晶运势

本地生成或通过 GitHub Actions 归档佩戴建议。完整范围见[自动化规格](docs/水晶运势-自动化规格.md)。

## 本地日志与 AI 归档

`logs/daily.log` 记录采集条数、缺失数、每次分析的耗时与失败原因、重试等待时间、推荐条数和报告相对路径。Windows 控制台同步显示进度。按日志中的 AI 归档目录定位本次分析：

`logs/ai/周期/报告起始日期/UTC时间-唯一编号/attempt-01/`

- `input.json`：实际发送的模型名、系统提示 `system`、观测数据 `user` 及采样参数。`user` 是可再次解析的 JSON 字符串，`hotspots` 保留编号、来源、标题、证据内容及符合来源规则的公开链接。重试会另建目录，保留当次修正提示。
- `output.json`：保存首个回答的正文 `content`（含未通过校验的回答）、状态 `success` / `rejected` / `error`、HTTP 状态、脱敏原因和毫秒耗时。无可提取回答时正文为空，不转存错误响应、响应头、鉴权或推理字段。

有热点时，`basis` 至少要引用一个真实编号，例如 `【H1】`。漏引或任一字段出现无效编号时，本次回答记为 `rejected`，在剩余次数内携带修正要求重试。无热点时不要求引用，也不能虚构编号。

提示词禁止宣称水晶功效或作绝对保证，生成后由人工审阅。程序不按这些措辞拦截或重试，仍校验格式、推荐品种、热点引用、外链和尖括号，并统一附加免责声明。外链错误示例：`recommendations[1].wear：禁止网址、域名或 Markdown 链接`，下标从 0 开始。普通日志不记录回答原句或网址。

每次启动按文件写入时间清理超过 30 天的记录，同日补跑不会覆盖上次的 AI 归档。`logs/` 已由 Git 忽略。归档会遮盖已知密钥、非公开地址和常见凭据，仍可能包含业务或个人信息，分享前请人工复核。

## Fork 后手动归档

公开仓库可将本机完整的 `config.yaml` 内容保存为 Actions Secret `REPORT_CONFIG_YAML`，避免公开专属服务地址。工作流在生成和推送时使用这份配置快照；未设置时读取仓库的 `config.yaml`。快照不包含密钥，本地配置变更后需重新同步此 Secret。

默认仅日报自动运行。周报、月报默认关闭，可在部署配置的 `schedule` 中分别将 `weekly`、`monthly` 设为 `true` 开启。手动补跑仍可选择任一周期。

1. Fork 仓库，在默认分支配置下文的模型和采集选项。托管运行器需要能访问服务，不能使用你电脑的回环地址。
2. 在 Settings → Secrets and variables → Actions 添加 `AI_API_KEY`；使用和风天气时，在和风天气控制台创建项目和 API KEY，设置 `QWEATHER_API_KEY`。不要提交 `.env`。
3. 在 Actions 启用工作流，选择「水晶佩戴报告」→ Run workflow，使用默认分支。日期留空取北京时间今天，补跑填写 `YYYY-MM-DD`。历史报告只应使用目标周期的可用资料。
4. 在 `reports` 分支查看 `reports/起始日期-daily.md`。首次写入时会带上默认分支中已有的历史报告，避免再次通知。请为归档保留这个分支名，允许 Actions 创建和更新该分支，不必放开默认分支保护。只有归档任务申请 `contents: write`。

定时、手动 `auto` 和未传周期的旧归档任务都只补缺。归档时再次检查远端，迟到的任务不会覆盖已归档的周期。只有手动指定 `daily`、`weekly` 或 `monthly` 才能更新对应周期，内容不变不提交，遇到冲突不强推。

生成成功但提交失败时，先检查 `reports` 分支。若仍缺报告、原制品未过期（保留 1 天），且原归档步骤显式检出默认分支，可在修复合并后只重跑失败的归档任务，核对检出的提交、归档版本和 `notify.log`。制品不可用时，再次确认报告缺失后，从最新默认分支按日期和具体周期重新生成。已归档但通知失败不适用此流程。

生成与归档任务默认只上传 `logs/` 顶层的 `.log` 运行日志，制品保留 30 天。公开仓库的报告和来源也会公开，私有仓库需登录并具备读取权限。

AI 输入输出不随普通日志上传。仅私有仓库可在 Settings → Secrets and variables → Actions → Variables 中新增仓库变量 `UPLOAD_AI_LOGS`，设为 `true` 后，后续运行（含失败重试）会单独上传 `ai-logs-*` 制品，保留 30 天。公开仓库即使设置该变量也不会上传。删除变量可停止后续上传，已有制品需单独删除。归档包含提示词、观测数据和模型文案，可能含私人信息，开启前请确认仓库读者的访问范围。

## Server酱个人微信

在 [Server酱 Turbo](https://sct.ftqq.com/) 登录并绑定微信，按后台提示启用微信通道，把以 `SCT` 开头的 SendKey 保存为 Actions Secret `SERVERCHAN_SENDKEY`，再把 `config.yaml` 的 `push.serverchan` 设为 `true`。关闭或省略 `push` 只归档。建议首次用未归档的日期试跑。

只在首次成功提交该周期后发送清单和固定到该次提交的报告链接。本地运行不推送。已有归档即使上次关闭推送或发送失败也不会自动补发，避免超时后重复通知；失败时查看 `notify.log`，可手动分享报告链接。

## 北京时间调度

默认分支每天北京时间 17:00（同日 UTC 09:00，`0 9 * * *`）触发，以实际运行的上海日期计算，可能延迟。Fork 后需启用定时工作流。`schedule.timezone` 固定为 `Asia/Shanghai`，`schedule.daily` 控制日报。省略整个 `schedule` 只自动生成日报。手动指定周期不受开关限制。工作流串行执行，若短时间提交多次，GitHub 可能替换尚在排队的运行。

另安排 16:50（UTC 08:50）预热，等到 17:00 才采集；18:00（UTC 10:00）计划最后一次补跑。三次定时运行只生成启用、到期且尚未归档的报告。GitHub 若延迟派发，实际运行可能晚于 18:00；北京时间 00:00 至 16:50 前只检查前一天，按前一天判断周一和月首，不提前生成今天的报告。历史补跑不使用今天的实时快照。已归档但推送失败的报告不会自动重发。

三次计划都依赖 GitHub 的定时派发。独立定时器可在北京时间 17:00 和 18:00 通过已登录的 GitHub CLI 调用 `gh workflow run daily.yml --repo 所有者/仓库名 --ref main -f period=auto`（按需替换默认分支）。`auto` 忽略日期，采用与定时任务一致的时间窗口和归档去重；指定日期重做请选具体周期。独立定时器需另行启用，运行机器需在线，实际送达时间还受 Actions 排队、模型和通知服务影响。

调度回归测试：Windows 运行 `./scripts/test.ps1`（需要 Git for Windows），Linux 运行 `bash scripts/test.sh`。日志见 `logs/tests.log`，测试在临时目录生成报告，不调用真实模型或推送渠道。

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
  read_timeout_seconds: 180
  attempts: 3
  validation_attempts: 3
```

2. 本地复制 `.env.example` 为 `.env`，仅填写密钥。非空系统环境变量 `AI_API_KEY` 优先于本地密钥。CI 使用同名 GitHub Secret。更换服务商时请同步更换密钥。

```dotenv
AI_API_KEY=替换为该服务的密钥
```

使用本机 Ollama 时，先安装并启动对应模型，然后在 `ai` 下设置 `base_url: http://127.0.0.1:11434/v1`、`model: qwen3:8b`、`auth: none`。免密模式不读取密钥。

- 地址保留服务商要求的版本路径，程序自动追加 `/chat/completions`。也可直接填写以该路径结尾的完整地址。远程服务使用 HTTPS，本机回环地址可用 HTTP。
- 默认 `bearer` 发送 `Authorization: Bearer …`。`api-key` 或 `x-api-key` 直接使用相应的请求头；`none` 不发送任何密钥。更换服务商时请一起更换密钥。
- 迁移旧配置：将原顶层模型参数或环境变量 `AI_BASE_URL`、`AI_MODEL`、`AI_AUTH` 的值移入 `config.yaml` 的 `ai` 节点，并将 `OPENAI_API_KEY` 改名为 `AI_API_KEY`。旧变量不再生效，程序不会自动选择服务商。
- `attempts` 限制每份报告的服务失败次数（超时、网络错误、HTTP 408、429、5xx 或服务响应结构异常）；鉴权失败等不可重试的 HTTP 错误立即停止。`validation_attempts` 限制回答格式或文案被拒次数，省略时沿用 `attempts`。两项均为 1–5，独立累计，任一达到上限即停止。
- 每份报告最多请求 `attempts + validation_attempts - 1` 次。两项均为 3 时，连续 3 次 504 就会停止；若前两次 504、第三次文案被拒，仍可修正，最多共 5 次请求。修正会重新请求完整 JSON，可能增加耗时和费用。使用配置快照时，只有需要单独调整校验上限才需同步 `REPORT_CONFIG_YAML`。
- `timeout_seconds` 控制连接、写入和等待连接池的超时。`read_timeout_seconds` 单独控制等待 AI 首次返回数据或后续数据的时间，不是整次请求的总时限。两项均大于 0 且不超过 300 秒。旧配置快照省略读取超时时，取 180 秒和 `timeout_seconds` 中较大的值，无需重新同步 Secret。实际读取超时见 `logs/daily.log`。
- GitHub Actions 生成任务上限为 60 分钟，包含预热、采集和各周期的重试。调高重试次数或读取超时后，任务可能在用完重试次数前超时。客户端等待时间延长不会改变上游网关的超时策略；若服务先返回 HTTP 504，按服务失败处理。
- 可选的 `temperature`、`max_tokens` 在 `config.yaml` 设置。未配置的可选参数不发送。模型需能容纳整合提示词，并在非流式 `choices[0].message.content` 中返回符合约定的 JSON。只提供其他原生协议的服务需开启兼容模式。

`prompt.txt` 载入整合版提示词和输出结构。`fortune/collectors.py` 提供观测和缺失项，`fortune/analyzer.py` 请求模型，`fortune/report.py` 校验并排版。报告在 `reports/`，运行日志在 `logs/`。自动归档和个人微信推送不等待人工审阅，公开仓库中的归档可直接访问。
