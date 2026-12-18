# 字面 LLM 接入与证据边界

## 配置

- 协议：OpenAI-compatible Chat Completions。
- 服务：`https://discovery-api.intern-ai.org.cn/v1`。
- 模型：`deepseek-v4.1-flash-1017`。
- 非敏感配置位于 `configs/llm.yaml`；API 密钥仅用于鉴权，不写入项目配置、源码、提示词、报告、trace 或 manifest。
- 优先读取 `LLM_API_KEY`，其次 `OPENAI_API_KEY`，最后读取本地 `~/.cache/agentic_soft_sensing/llm.env`（`LLM_API_KEY=...`，建议权限 `0600`）。该缓存目录不属于项目快照；迁移环境时应重新设置环境变量或安全注入密钥。
- 可覆盖 `LLM_BASE_URL`、`LLM_MODEL`、`LLM_TIMEOUT_SECONDS`、`LLM_MAX_TOKENS`、`LLM_TEMPERATURE`、`LLM_CREDENTIAL_FILE`、`LLM_MAX_RETRIES`、`LLM_RETRY_BACKOFF_SECONDS`、`LLM_MAX_RETRY_WAIT_SECONDS`。非本机地址必须使用 HTTPS；客户端不跟随重定向，避免密钥转发到其他域。默认对 429/500/502/503/504 最多重试 2 次，尊重可接受范围内的 `Retry-After`；每次尝试及等待均记录。

## 命令

```bash
python run.py llm-status
python run.py llm-probe
python run.py llm-benchmark
python run.py phase4 --llm
python run.py phase6 --llm
```

- `llm-status` 不发送网络请求，只报告配置是否存在、模型、服务与密钥来源类别。
- `llm-probe` 只发送通用提示 `Reply with OK only.`，不发送工业数据。
- `llm-benchmark` 对 8 个合成算子任务做字面 LLM 选择，并与 A0 确定性规划、A8 固定规则、A9 仅规划比较；专业工具在本地执行。仅发送任务描述、结构化状态及当前工具集的通用算子契约，不发送工业数据行或标签。候选算子限制为本地可执行工具集，避免模型选择未实现工具而被误判为执行失败；不向模型提供期望算子或 MCAR 阈值提示。模型只选主算子，依赖与要求的输出验证由本地展开。
- `phase4 --llm` 与 `phase6 --llm` 显式启用字面 LLM 算子对照。默认运行不访问网络，保持离线复现。
- `llm-benchmark --skip-probe` 可跳过初始探针；仅在已独立验证连通性时使用。

## 证据与安全

- `reports/llm/probe.json`：连通性、模型、时延、服务返回的 token 用量（若提供），不含密钥。
- `reports/llm/operator_benchmark.json` / `LLM_BENCHMARK.md`：逐任务选择、计划正确性、依赖、工具执行、错误、时延与用量；不含密钥。
- 字面模型只选择已注册算子；未知选择不执行。LLM 不直接计算数值、不批准更新、不执行部署或回退。
- 该基准只覆盖合成算子选择。它不是迁移/缺失适配/诊断/生命周期的 LLM 收益证据，也不是跨设备或现场安全证据。
- 若服务不可达、鉴权失败或返回空响应，状态明确标为错误；不把“配置存在”当作“连通成功”或“假设已验证”。
- 最新独立运行：`reports/llm/LLM_BENCHMARK.md` / `operator_benchmark.json`，8/8 计划正确且本地执行成功；A0 与 A8 固定规则同为 8/8，不能据此声称 LLM 增益。调试轮的空响应、429 和最终无重试成功见 `reports/llm/RUN_HISTORY.md`。
