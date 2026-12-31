# Contributing to HLRun

感谢参与！HLRun 是一个把“可信评估与实验纪律”放在第一位的开源项目。任何功能贡献都不能以削弱隔离、隐藏失败或污染留出集为代价。

## 开发环境

只需要 Python ≥ 3.11 和 Git（核心零第三方运行时依赖）。Docker 测试可选。

```bash
git clone <your-fork-url> hlrun
cd hlrun
python3 -m pip install -e . --no-build-isolation   # 离线环境可用 --no-build-isolation
python3 -m unittest discover -s tests -v
```

如需启用 Docker 沙盒测试（需要有可用的 Python 镜像）：

```bash
export HLRUN_DOCKER_TESTS=1
export HLRUN_DOCKER_IMAGE=python:3.12-slim
python3 -m unittest discover -s tests -v
```

## 提交 PR 的硬规则

1. **绝不弱化信任边界**：不要给策略传入环境 seed；不要把 holdout/audit 分数或种子写进 `evidence` / `trials.jsonl` / prompt；不要放宽 `contract_checks.py` 的默认约束或白名单。如果做可配置项，默认必须保持安全值。
2. **失败必须留档**：新增任何拒绝/异常路径时，确保它写入 `trials.jsonl` 和 SQLite，并且触发工作树/分支回滚，不要静默跳过失败候选。
3. **种子纪律**：搜索/调参代码永远不能读取 `holdout` 或 `audit` 种子。跨 split 的种子交集测试必须继续通过。
4. **测试先行**：修复 bug 或新增门禁规则时附回归测试。特别是涉及权限、路径穿越、符号链接、超时、环境步数统计的改动。
5. **零依赖优先**：核心运行时继续保持纯标准库。新增重型依赖前请先开 issue 讨论（必要时放到可选 extras 或外部适配器里）。
6. **许可证清洁**：贡献代码默认以 Apache-2.0 授权。不要直接复制无 LICENSE 仓库（例如翁家翌两篇主仓根目录代码）或许可证不兼容仓库（如 CC BY-NC-SA 4.0 的 HyperAgents）的源码片段。借鉴思路请写清出处。

## 目录速览

- `src/hlrun/envs/`：环境物理与规则（策略 Agent 禁止修改的部分）
- `src/hlrun/sandbox.py`、`worker.py`：沙盒子进程/容器执行
- `src/hlrun/evaluation.py`、`evidence.py`、`contract_checks.py`：宿主计分、证据压缩与平台契约
- `src/hlrun/orchestrator.py`：级联门禁、多分支 worktree、晋升/回滚与预算控制
- `src/hlrun/versioning.py`、`ledger.py`、`report.py`：Git DAG、账本与报告
- `src/hlrun/agent.py`：`AgentClient` 接口与 `CommandAgentClient`
