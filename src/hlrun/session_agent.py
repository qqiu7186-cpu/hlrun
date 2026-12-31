"""External session-based Coding Agent bridge for true Heuristic Learning.

Mirrors Jiayi Weng's LBG operator loop: the platform hands an evidence pack and
an isolated working directory to an external LLM coding-agent session, waits for
the agent to edit policy/state-detector/controller/tests/memory and write a
proposal.json, then takes over for sandbox evaluation, gates and versioning.
"""

from __future__ import annotations

import json
import time
from pathlib import Path
from typing import Any

from .agent import AgentCancelled, AgentClient, NoMoreProposals, StructuredChange


def build_session_task_text(
    evidence: dict[str, Any],
    bridge_dir: Path,
    repo_path: Path,
    iteration: int | None = None,
) -> str:
    env_name = (evidence.get("environment") or {}).get("name", "breakout")
    is_probe_env = env_name == "ant"
    contract = (evidence.get("environment") or {}).get("observation_contract", "")
    domain_ctx = evidence.get("domain_context") or ""
    domain_section = f"## 领域背景与动力学/业务知识（任务作者提供）\n{domain_ctx}\n\n" if domain_ctx else ""
    obj_info = evidence.get("task_objective") or {}
    obj_section = f"适应度目标：指标 `{obj_info.get('fitness_metric', 'score_mean')}`，优化方向 `{obj_info.get('direction', 'maximize')}`（fitness 字段已归一化为越大越好）。\n" if obj_info else ""
    return f"""# Heuristic Learning 任务：迭代维护一套 Heuristic System（HS）

你不是在训练神经网络权重，也没有奖励模型参数。你要像工程师一样直接维护、修改并改进一套程序策略系统（Heuristic System）。
这是第 {iteration or '?'} 轮 HL 迭代。
{obj_section}
{domain_section}
## 你的工作目录（独立 Git worktree）
`{repo_path}`

请在这个目录里阅读和修改文件。策略目录内核心文件：
- `policy.py`：策略入口（`create_policy(config)` -> `.act(observation)`）
- `state_detector.py`：显式状态表示与检测器（可自由扩展特征、状态估计、缓存）
- `controller.py`：规则、模式机、预测/规划与控制逻辑（HS 的主体，鼓励拆分为清晰的局部模块）
- `config.yaml`：超参数/阈值（扁平 `key: value`，列表用英文逗号分隔字符串）
- 若 `observation` 含 `action_space`：`type="discrete"` 时 `act` 返回整数 `0..n-1`；`type="box"` 时 `act` 返回与 `low`/`high` 等长的浮点列表（向量观测在 `observation['obs']`）
- 若 `observation` 含 `actions` 候选动作列表，策略 `act` 返回值必须先做 `idx = max(0, min(idx, len(actions)-1))` 边界钳制，绝不返回越界索引
- `memory.md`：**HS 的跨轮显式记忆文件**。请阅读它，并把本轮新确认的物理/环境事实、有效机制、已证伪假设和开放问题更新进去（同时压缩过时的内容，避免无限膨胀）
- `tests/`：回归测试（`test_*.py` 必须全绿，禁止放水或删断言）与探针脚本（`probe_*.py`）

## 动作与观测契约（严格）
`{contract}`
环境 `reset(seed)` 由平台调用，但策略自己的 `reset()` **不接收任何参数**——你拿不到环境 seed，也不允许背种子表。
源码静态审计禁止在 `tests/` 以外的策略 `.py` 文件里：import os/subprocess/socket/ctypes/urllib/pathlib/shutil/threading 等；调用 `open()/eval()/exec()/input()`。允许 `math`、`statistics`、`collections`、`random` 等纯计算库（3D Ant 也可用标准库 `math`）。

## 可选工作方式：先 probe（探针）还是直接改策略？
你可以只做一次诊断探针（不提交策略改动），也可以直接提出策略结构改进：
1. **直接改策略**（推荐，除非你确实缺少关键物理/观测事实）：修改允许的文件并补充回归测试，写 `proposal.json`，其中 `change_type` 为 `"structural"`（改规则/检测器/状态机/预测规划结构）或 `"scalar"`（仅调参数）或 `"refactor"`（行为不变简化代码与降复杂度）。
2. **诊断探针**（`change_type: "probe"`）：如果你想测量动作-响应动力学、碰撞延迟、观测尺度、可达速度、落点误差或步态响应曲面，把测量脚本写到 `tests/probe_<name>.py`（可 import 环境或 policy；也可 import os/json，该目录豁免线上源码审计）。
   - 脚本内可通过 `sys.path` 已注入的平台包导入 `from hlrun.envs import make_env`，在沙盒里运行真实物理环境探测（例如 `env = make_env("{env_name}")`）。
   - 注意：`env.step(action)` 返回含 `terminated` 和 `truncated` 的 dict；回合结束后必须调用 `env.reset(seed)` 才能继续 `step`，否则环境会抛 RuntimeError。
   - 若统计了消耗的环境步数，在脚本全局变量里设置 `HLPROBE_ENV_STEPS = <int>`（会计入总预算）。
   - 把打印出来的测量结论精简输出到 stdout（平台会把 stdout 尾部作为 `recent_probe_findings` 传给下一轮！），并把关键结论写进 `memory.md`。

## 平台会帮你做（你不用做、也不允许做）
- 不要 `git commit` / `git tag` / 改 git 历史（平台统一提交与打 tag，或回滚）。
- 不要改环境物理、计分规则、`max_steps` 或任何策略仓库外的文件。
- 平台收到你的产出后会依次运行：变更白名单与 diff 审查 → `tests/test_*.py` 单测 + 平台不可变契约测试 → 沙盒 dev 种子并行评估 → 门禁与隐藏物理域/留出集门禁（holdout 种子与分数对你完全隐藏）。

## 完成后必须输出的文件
请先阅读 `{bridge_dir / 'evidence.json'}` 中的完整证据（含上一轮 dev 指标、Top 失败类别、失败回放 HTML 与 PNG 末帧路径、死胡同列表、上一轮 memory 和最近 probe 发现）。

当你完成代码修改和自测后，将结构化提案 JSON 写到：
`{bridge_dir / 'proposal.json'}`
格式如下（所有字段必填，字符串简洁清晰）：
```json
{{
  "diagnosis": "本轮观察到的核心问题（引用证据中的具体指标/失败分类）",
  "hypothesis": "为什么这个代码/结构改动会改善泛化表现的可证伪假设",
  "change_type": "structural | scalar | refactor | probe",
  "signature": "short_snake_case_unique_id",
  "changed_files": ["实际修改/新增的文件相对路径列表，必须与 git status 完全一致"],
  "expected_metric": "预期哪个指标在什么范围变化"
}}
```
`changed_files` 必须与实际 git 变更完全一致（包括你修改的 `memory.md`、`tests/probe_*.py`）。写完后，最后创建一个空标记文件：
`{bridge_dir / 'DONE'}`
"""


class ExternalSessionAgent(AgentClient):
    """Bridges `hlrun` to an external coding-agent session via filesystem handshake."""

    def __init__(self, session_root: str | Path, timeout_sec: float = 1200.0, max_poll_interval: float = 0.5):
        self.session_root = Path(session_root).resolve()
        self.timeout_sec = float(timeout_sec)
        self.max_poll_interval = float(max_poll_interval)
        self.cancel_event = None
        self.round_counter = 0
        # Resume safety: never overwrite or consume stale round directories from a prior runner.
        for child in self.session_root.glob("round_*"):
            parts = child.name.split("_")
            if len(parts) >= 2 and parts[1].isdigit():
                self.round_counter = max(self.round_counter, int(parts[1]))

    def propose(self, evidence: dict[str, Any], repo_path: Path, branch_index: int = 0) -> StructuredChange:
        self.round_counter += 1
        bdir = (self.session_root / f"round_{self.round_counter:03d}_b{branch_index}").resolve()
        bdir.mkdir(parents=True, exist_ok=True)
        (bdir / "evidence.json").write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")
        task_text = build_session_task_text(evidence, bdir, Path(repo_path).resolve(), self.round_counter)
        (bdir / "TASK.md").write_text(task_text, encoding="utf-8")
        # Announce ready-for-agent marker file so external orchestrator knows exactly what to do
        manifest = {
            "round": self.round_counter,
            "bridge_dir": str(bdir),
            "repo_path": str(Path(repo_path).resolve()),
            "task_file": str(bdir / "TASK.md"),
            "proposal_file": str(bdir / "proposal.json"),
            "done_file": str(bdir / "DONE"),
            "status": "waiting_for_agent",
        }
        (bdir / "ready.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")

        deadline = time.monotonic() + self.timeout_sec
        proposal_path = bdir / "proposal.json"
        done_path = bdir / "DONE"
        while time.monotonic() < deadline:
            if self.cancel_event is not None and self.cancel_event.is_set():
                raise AgentCancelled("Session cancelled by operator")
            if proposal_path.exists() and done_path.exists():
                # Validate JSON is complete (written atomically or finished write)
                try:
                    data = json.loads(proposal_path.read_text(encoding="utf-8"))
                except json.JSONDecodeError:
                    time.sleep(0.3)
                    continue
                manifest["status"] = "proposal_received"
                (bdir / "ready.json").write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
                return StructuredChange.from_dict(data)
            time.sleep(self.max_poll_interval)

        raise TimeoutError(f"External session agent did not deliver proposal within {self.timeout_sec}s (bridge: {bdir})")
