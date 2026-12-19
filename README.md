# 每日水晶运势

当前可在本机生成日报。完整范围和部署目标见[自动化规格](docs/水晶运势-自动化规格.md)。

## 本地试跑

安装 [uv](https://docs.astral.sh/uv/)，按下方说明配置模型服务后，在仓库根目录运行。首次运行会下载 Python 3.11 和依赖。每次生成日报都会调用配置的模型。

| 模式 | Windows PowerShell 5.1+ | Linux / macOS |
| --- | --- | --- |
| 生成今天的日报 | `./scripts/daily.ps1` | `bash scripts/daily.sh` |
| 指定日期 | `./scripts/daily.ps1 -Date 2026-12-22` | `bash scripts/daily.sh --date 2026-12-22` |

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

- 地址保留服务商要求的版本路径，程序自动追加 `/chat/completions`。也可直接填写以该路径结尾的完整地址。优先使用 HTTPS，本机回环地址可用 HTTP。
- 局域网模型若只提供 HTTP，在 `config.yaml` 的 `ai` 下添加 `allow_private_http: true`，与 `base_url` 同级。此项默认关闭，仅适用于直接填写的 `10.0.0.0/8`、`172.16.0.0/12` 和 `192.168.0.0/16` 私网地址。HTTP 明文传输密钥和内容，仅限可信网络。GitHub 托管运行器默认无法访问本地局域网。
- 默认 `bearer` 发送 `Authorization: Bearer …`。`api-key` 或 `x-api-key` 直接使用相应的请求头；`none` 不发送任何密钥。更换服务商时请一起更换密钥。
- 迁移旧配置：将原顶层模型参数或环境变量 `AI_BASE_URL`、`AI_MODEL`、`AI_AUTH` 的值移入 `config.yaml` 的 `ai` 节点，并将 `OPENAI_API_KEY` 改名为 `AI_API_KEY`。旧变量不再生效，程序不会自动选择服务商。
- `weather`、`collectors`、`push`、`schedule` 为后续功能预留，目前只校验格式。天气和推送密钥暂时可留空。
- 超时、尝试次数和可选的 `temperature`、`max_tokens` 在 `config.yaml` 设置。未配置的可选参数不发送。模型需能容纳整合提示词，并在非流式 `choices[0].message.content` 中返回符合约定的 JSON。只提供其他原生协议的服务需开启兼容模式。

`prompt.txt` 载入整合版提示词和输出结构。真实节气由 `fortune/collectors.py` 计算，`fortune/analyzer.py` 请求模型，`fortune/report.py` 校验并排版。当前热点、天气与星象均标注缺失。报告在 `reports/`，运行日志在 `logs/`。内容校验只覆盖常见违规表达，公开分享前请复核。
