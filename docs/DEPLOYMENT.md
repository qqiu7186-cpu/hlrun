# Heuristic Learning 真实落地手册（接入自有系统 / 接模型 API / 硬约束门禁 / 部署）

本文档面向把 HLRun 接入**真实业务系统或工业仿真环境**的团队。HLRun 落地的核心是：**Heuristic System（代码策略系统）由 Coding Agent 在证据驱动下修改，平台负责隔离执行、硬约束和业务门禁、版本回滚与成本/预算控制**。

---

## 1. 一图看懂生产落地架构

```text
你的真实业务系统 / 仿真器 (包装为 Environment 插件)
        │  reset(seed) / step(action) / episode_kpis()
        ▼
┌──────────────────────────────────────────────────────────┐
│  HLRun 平台控制面 (hlrun web，Docker 或本机运行)            │
│  · 硬约束门禁（dev 与隐藏旺季留出集双重校验，违反即回滚）     │
│  · 业务指标对比（mean / success_rate / kpis / 复杂度）       │
│  · 预算保护（累计 API 美元成本 + 累计环境步数）               │
│  · Git DAG 版本谱系与不可变账本 trials.jsonl               │
└──────────────┬───────────────────────────────────────────┘
               │ 证据包 JSON + 策略仓库完整源码
     ┌─────────┴──────────┬───────────────────────┐
     ▼                    ▼                       ▼
OpenAI 兼容 API       Coding Agent CLI         外部 Agent 会话桥
(--agent api)         (--agent command)        (--agent session)
DeepSeek / OpenAI     claude -p / codex exec   Codex/Claude 会话、
通义 / Ollama / vLLM  自动多轮 CLI             自有 Agent 编排
```

---

## 2. 接入你自己的业务系统（自定义环境插件）

只需写一个 Python 文件，继承 `hlrun.envs.Environment`，放入你的业务物理/调度逻辑。**你的环境代码住在策略仓库之外**，Agent 永远改不到它（防奖励篡改）。

### 最小接口契约

```python
from hlrun.envs import Environment

class MyBusinessEnv(Environment):
    name = "my_business"

    def reset(self, seed: int) -> dict:
        # 固定 seed 初始化场景（dev 可在此做域随机化；domain_shift=True 时加载更严苛工况）
        ...
        return self._obs()

    def step(self, action) -> dict:
        # 应用动作、推进仿真，返回标准字段
        # terminated/truncated: 是否结束；success: 是否达成目标；termination_reason: 失败分类字符串
        # info: 调试中间变量；reward: 数值
        return {
            "observation": self._obs(),
            "reward": 0.0,
            "terminated": self.done,
            "truncated": False,
            "action_valid": valid,
            "success": is_success,
            "termination_reason": reason_str,  # 如 "completed" / "over_budget" / "unsafe"
        }

    def is_valid_action(self, action) -> bool:
        # 平台单测契约与运行时合法性都调它
        ...

    def episode_kpis(self) -> dict[str, float]:
        # 可选但强烈推荐：自定义业务 KPI 会自动汇总均值进入 experiment.json / 证据包 / 约束门禁
        return {"on_time_rate": ..., "energy_kwh": ..., "defect_rate": ...}

    def close(self) -> None:
        pass
```

可直接参考仓库自带的两个落地样板：
- **`src/hlrun/envs/dispatch.py`**：4 机台异构排产，换线成本、交期、优先级、旺季订单潮域偏移，动作使用**候选动作列表索引接口**（`observation['actions']` 是候选派工动作数组，`act` 返回下标）。在平台上零额外配置即可选用。
- **`examples/custom_env_plugin.py`**：外部独立文件形式的**库存补货环境**插件，演示 `file.py:ClassName` 方式挂载。

### 动作接口推荐两种模式

1. **候选动作索引模式（排产、调度、派单、交通信号、库存动作档）**：
   - 环境在 `observation["actions"]` 里给出当前合法候选动作描述列表（如 `[{"type": "dispatch", "job_id": 3, ...}, {"type": "hold"}]`），最后一项固定为安全兜底 `{"type": "hold"}`；
   - 策略返回 `0 <= idx < len(actions)` 的整数下标；策略 `policy.py` 内做好 `idx = max(0, min(idx, len(actions)-1))` 钳制。
   - **好处**：合法动作掩码由环境管理，模型改代码时无需关心底层协议，也几乎不会发出越界动作。
2. **直接物理/参数值模式（连续控制、力矩、速度指令）**：返回浮点数组或标量，覆写 `is_valid_action` 校验维度和范围。

### 接入命令

```bash
# 使用内置 dispatch 业务环境（无需任何第三方包）
hlrun experiment create --env dispatch \
  --seeds 1..10 --holdout-seeds 1000..1009 \
  --constraints '{"kpi_on_time_rate": ">=0.35", "illegal_actions": "<=0"}' \
  --name prod-dispatch --agent api

# 接入你自己目录里的 Environment 子类
hlrun experiment create \
  --env /abs/path/to/your_env.py:YourEnvClass \
  --policy ./your_initial_policy_dir \
  --seeds 1..10 --holdout-seeds 1000..1009 \
  --constraints '{"kpi_defect_rate": "<=0.03", "illegal_actions": "<=0"}'
```

---

## 3. 硬约束门禁（防止“分数好看但业务不能用”）

`constraints` 是一个 JSON 字典，键为约束条件、值为比较式（或直接写成字符串键如 `"kpi_on_time_rate>=0.5": true`）。两种等价写法：

```json
{
  "kpi_on_time_rate": ">=0.50",
  "kpi_energy_kwh": "<=420.0",
  "illegal_actions": "<=0"
}
```

规则：
- 指标名不带 `kpi_` 前缀时，自动匹配平台内置指标（如 `success_rate`、`timeout_rate`、`illegal_actions`、`score_worst`）或环境的 `kpis` 字段；
- **dev 违反任一约束**：立即拒绝并回滚，理由记入死胡同（含哪项 KPI 是多少、违反了哪条约束），下一轮 Agent 会读到并修正方向；
- **隐藏 holdout（旺季/偏移分布）违反约束**：即使 dev 表现很好，也会以“在隐藏留出域违反硬约束（过拟合）”拒绝晋升，但具体 holdout 数值不回传给 Agent。

---

## 4. 接入模型 API（推荐落地方式，`--agent api`）

HLRun 内置 `OpenAICompatAgent`（纯 Python 标准库实现，无第三方 SDK 依赖），支持所有 OpenAI `/chat/completions` 兼容接口。

### 支持的模型服务配置

| 服务 | `--api-base-url` / `base_url` | `--api-model` 示例 | `api_key_env`（环境变量名） |
|---|---|---|---|
| DeepSeek | `https://api.deepseek.com/v1` | `deepseek-chat` / `deepseek-reasoner` | `DEEPSEEK_API_KEY` |
| OpenAI | `https://api.openai.com/v1` | `gpt-4o` / `gpt-4o-mini` | `OPENAI_API_KEY` |
| 通义千问（阿里云百炼） | `https://dashscope.aliyuncs.com/compatible-mode/v1` | `qwen-plus` / `qwen-max` | `DASHSCOPE_API_KEY` |
| Kimi / Moonshot | `https://api.moonshot.cn/v1` | `moonshot-v1-32k` | `MOONSHOT_API_KEY` |
| 本地 Ollama | `http://127.0.0.1:11434/v1` | `qwen2.5-coder:7b` | 无需密钥（填任意环境变量名） |
| 本地 vLLM | `http://127.0.0.1:8000/v1` | 你部署的模型名 | 服务启动时设的 key 或任意值 |

### 安全使用 API 密钥（非常重要）
- **CLI / 服务端环境变量（推荐）**：先 `export DEEPSEEK_API_KEY=sk-xxx` 再启动 `hlrun web` 或运行 CLI。密钥只存在于进程内存中。
- **Web 界面临时填写**：在 Web 新建实验或监控页填临时密钥，密钥只存在 `JobManager` 的内存字典中，**绝不写入 `manifest.json`、`job.json`、`trials.jsonl`、账本 SQLite 或 proposal 文件**。自动化测试专门验证了这一点。

### 自动写文件、自修复与成本控制机制（为何比“裸跑脚本”适合生产）
1. **平台代写文件 + 自动核对 git diff**：模型只返回 `{files: {"controller.py": "完整源码"}}`。平台负责校验路径白名单并写入工作树，然后用 git 计算真实改动文件列表——彻底避免模型漏报/错报 `changed_files` 导致的大量预检误拒。
2. **本地自测 + 有界自修复（`max_test_repairs`，默认 1–2 次）**：写入后平台先在进程内跑 `compile`、平台 AST 源码审计和仓库 `unittest`；如果失败，把真实报错尾部回喂模型修正，修好才进入昂贵的回合仿真评估。
3. **Token 用量与美元成本记账**：自动从 API 返回的 `usage.prompt_tokens` / `completion_tokens` 估算成本（按内置常见模型单价表或你传入的单价），累计进账本 `cost_usd`；达到 `--max-api-cost-usd` 预算后停止下一轮 Agent 调用，防止失控刷 API。
4. **每轮独立 Git 谱系与回滚**：所有候选无论成败都留档，接受后打 tag `v2/v3...`，失败自动回滚到 `champion`。

### CLI 完整示例

```bash
export DEEPSEEK_API_KEY="sk-你的密钥"

# 在已有的 dispatch 业务实验上自动跑 10 轮，预算上限 5 美元
hlrun agent improve prod-dispatch \
  --agent api --api-model deepseek-chat --api-base-url https://api.deepseek.com/v1 --api-key-env DEEPSEEK_API_KEY \
  --max-iterations 10 \
  --constraints '{"kpi_on_time_rate": ">=0.35", "illegal_actions": "<=0"}'
```

也可以同时限制累计仿真环境步数（创建时 `--max-env-steps`），双预算兜底。

---

## 5. Docker 一键部署平台（团队共享 / 服务器常驻）

平台前端已预构建进包，不需要 Node 构建。

### 方式 A：本机直接跑（最快）

```bash
pip install .
export DEEPSEEK_API_KEY="sk-xxx"    # 如果要用 API 直连
hlrun web --host 127.0.0.1 --port 8787 --max-concurrent-jobs 2
```

### 方式 B：Docker / Docker Compose（服务器隔离运行）

```bash
# 构建一体化镜像
docker build -f docker/Dockerfile.platform -t hlrun-platform:latest .

# 运行（把 API key 用环境变量传进去；实验数据挂载在持久卷）
docker run -d --name hlrun \
  -p 8787:8787 \
  -e DEEPSEEK_API_KEY="$DEEPSEEK_API_KEY" \
  -v hlrun_data:/data \
  hlrun-platform:latest

# 或者直接 docker compose up -d（已自带 docker-compose.yml）
export DEEPSEEK_API_KEY="sk-xxx"
docker compose up -d --build
```

打开 `http://<服务器IP>:8787/` 即可访问 Web 控制台。

**安全部署提醒**：
- 平台的 Web 服务提供提交命令执行的能力，**不要在公网裸奔**。对外提供服务时请放在带认证的反向代理之后（Nginx Basic Auth / OAuth2-Proxy / 企业网关），或使用 SSH 隧道访问。
- 如果在容器内运行平台，并希望评测用外层 Docker 沙盒（`sandbox=docker`）强隔离策略代码：在 Linux 服务器上运行时挂载 Docker socket（`-v /var/run/docker.sock:/var/run/docker.sock`）并拉取好 `python:3.12-slim`；否则在容器内选择 `local` 沙盒（由外层平台容器本身充当第一层隔离）。

---

## 6. 团队落地工作流建议

1. **第一阶段（1–2 天）**：把你当前最有效的人工规则或现有 Python 策略包装成初始 `policy.py`，把生产仿真器或回放数据模拟器包装成 `Environment`。定义清楚：分数 = 业务收益、`episode_kpis()` = 运营 KPI、`constraints` = 产线不能破的红线（安全/交期/不良率）。
2. **第二阶段（观察 5–10 轮）**：用 `--agent api`（DeepSeek / OpenAI）跑 5–10 轮，设小预算（如 5–10 美元）和较小 dev 种子数（10–20 个）。在 Web 控制台看每轮的诊断、假设、diff 和回放，确认它改的方向符合业务常识、没有在钻评分漏洞。
3. **第三阶段（验证留出分布）**：检查 champion 在**隐藏旺季/边界负载 holdout**上的 KPI 是否同样稳健（平台账本里操作员可见 holdout 列）。只有你确认通过的 tag（如 `v4`），才导出策略目录集成回你的生产系统——生产代码仓库直接使用 `git archive v4` 导出的纯 Python 策略即可，不依赖 HLRun 运行时。
4. **第四阶段（持续维护）**：生产运行中出现的新失败案例（新的工单模式、极端传感器读数、异常日志）整理成固定的 `dev` 或回归测试 `tests/test_*.py` / golden trace，再周期性触发 HL 维护。这正是翁家翌说的“把旧能力固化成回归测试，显式 memory 记录教训，防止规则堆成屎山”。
