# 接入你自己的 Coding Agent

HLRun 不绑定任何模型或厂商，通过统一的 `AgentClient` 接口与策略系统连接。

## 1. 最快方式：外部 CLI 命令（`CommandAgentClient`）

CLI 会把完整的 prompt（包含压缩后的 evidence JSON 和明确的文件权限规则）通过 **stdin** 传给命令，并以策略仓库的隔离 Git worktree 作为当前工作目录运行该命令。

Agent 任务要求：
1. 直接在工作目录里编辑白名单文件（`policy.py`、`state_detector.py`、`controller.py`、`config.yaml`、`tests/*.py` 或新增根目录 `.py` 模块）。
2. **不要自己执行 `git commit` 或 `git tag`**——提交与回滚由控制器统一负责。
3. 在 stdout 最后输出一个 JSON 对象（推荐包在 ```` ```json ```` 代码块里）。

### 示例命令

```bash
# Claude Code（非交互模式从 stdin 读 prompt）
hlrun agent improve latest \
  --command "claude -p --permission-mode acceptEdits" \
  --max-iterations 5 --max-api-cost-usd 20

# Claude Code 输出 JSON envelope（平台会自动解析其中的 result 字段与 total_cost_usd）
hlrun agent improve latest \
  --command "claude -p --output-format json --permission-mode acceptEdits"

# Codex CLI
hlrun agent improve latest --command "codex exec -" --max-iterations 5

# Gemini CLI（-p 非交互）
hlrun agent improve latest --command "gemini -p" --max-iterations 3

# 自定义脚本：也支持 {prompt_file} 和 {repo} 占位符
hlrun agent improve latest \
  --command "python3 /abs/path/my_agent.py --prompt {prompt_file}" \
  --agent-timeout-sec 600
```

> 说明：不同 CLI 的非交互 flag 随版本变化，请以你本机 `claude --help` / `codex --help` / `gemini --help` 为准。平台会把 Agent 原始 stdout/stderr、prompt 和耗时保存在 `iterations/.../agent_branch_0/` 供审计。

### 成本记录

`proposal` 里可选带 `"cost_usd": 0.35`。若 Agent CLI 输出含 `total_cost_usd` 的 JSON envelope，`CommandAgentClient` 也会自动提取并计入 `ledger.total_api_cost_usd()`。创建实验时配置 `--max-api-cost-usd` 后，下一轮开始前沿账检查预算。

## 2. 输出 JSON 契约（`StructuredChange`）

```json
{
  "diagnosis": "挡板只追踪球的当前位置，墙面反弹后追球过慢，漏球占失败 67%",
  "hypothesis": "加入墙面反射落点混合预测后，挡板能提前横向到位，减少 missed_ball",
  "change_type": "structural",
  "signature": "bounce_blend_v1",
  "changed_files": ["controller.py", "config.yaml", "tests/test_bounce.py"],
  "expected_metric": "dev score_mean 提升 >= 20，missed_ball 从 6 降至 <= 4",
  "cost_usd": 0.12
}
```

- `change_type` 取值：
  - `"structural"`：改规则结构、状态检测、预测模型；
  - `"scalar"`：只调 `config.yaml` 阈值参数；
  - `"refactor"`：不改行为的代码简化。门禁要求 `score_mean` 保持在容差内（默认最多掉 1 分）**且 `complexity_score` 严格下降**。
- `signature`：简短的假设族标识（snake_case，平台清洗为安全字符）。失败或被拒后，下一轮 evidence 的 `dead_ends_do_not_repeat` 会带着同一个 `signature`、拒绝原因和测试报错摘要回来，防止 Agent 反复提交同一个失败想法。

## 3. Python 原生接口（`AgentClient` 子类）

如果你想在 Python 进程内接自己的模型循环（OpenAI SDK、Anthropic SDK、本地模型），直接继承 `AgentClient`：

```python
from pathlib import Path
from hlrun.agent import AgentClient, StructuredChange, NoMoreProposals

class MyAgent(AgentClient):
    def propose(self, evidence: dict, repo_path: Path, branch_index: int = 0) -> StructuredChange:
        # 1. 你可以把 evidence 发给模型，让模型输出代码或 unified diff；
        # 2. 在你的封装里安全地把编辑应用到 repo_path 下允许的文件；
        # 3. 如果判断搜索已收敛，抛出 NoMoreProposals()，平台会干净停止（不记为失败提案）。
        if evidence["parent"]["metrics_dev"]["score_mean"] > 450:
            raise NoMoreProposals("Target reached")
        return StructuredChange(
            diagnosis="...", hypothesis="...", change_type="structural",
            signature="my_change_v1", changed_files=["controller.py"],
        )
```

然后在脚本里调用：

```python
from hlrun.orchestrator import ExperimentManager
from hlrun.report import write_reports

mgr = ExperimentManager(".hlrun")
res = mgr.improve("latest", agent_client=MyAgent(), max_iterations=10, branches=2)
write_reports(res["experiment_dir"])
```

## 4. Agent 收到的证据里有什么、没有什么

`evidence` 典型大小约 6–16 KB，包括：

- 父版本 dev 指标（均值、标准差、最差分、成功率、超时率、非法动作数、方向翻转均值、平均决策耗时、失败原因分布）；
- 相对初始基线 `v1` 的 dev 差值；
- **Top 3 失败类别**（数量、占失败比例、含义说明、代表性 `replay_html` 与 `final_frames_png` 路径）；
- 得分最低的 3 个回合（含回放与异常摘要）；
- 最近几次被采纳改动的假设与复杂度变化；
- `dead_ends_do_not_repeat`（含失败签名、测试 stderr 摘要和门禁拒绝原因）；
- 相对 `v1` 的 `git diff`（首尾保留、超长截断）、当前复杂度指标；
- 累计环境步数预算和 API 成本预算状态；
- 截断到最近 5,000 字符的安全 `journal_tail`（已剔除 holdout 事件）。

**不包含**：holdout/audit 种子列表、holdout/audit 分数、原始几 MB 的完整 stdout。如果 Agent 需要看具体回合，它可以（通过自己的读文件工具或视觉能力）查看给出的 HTML 回放和 PNG 末帧图。

## 5. 并行分支（多方案竞争）

`--branches N`（`N > 1`）时，平台为每个分支建独立 Git worktree，并传入 `evidence["branch_index"]` 与 `evidence["total_branches"]`。如果你写自定义 Agent，建议读取 `evidence["branch_index"]` 做假设分工，例如：

- 分支 0：改状态预测/运动学；
- 分支 1：改状态机/卡死检测；
- 分支 2：只做标量参数调整或代码重构。

所有分支在同一组固定 dev seeds 上打分，控制器择优做隐藏留出检查后晋升 champion，其余分支标记为 `outcompeted_by_better_branch` 并完整留档。
