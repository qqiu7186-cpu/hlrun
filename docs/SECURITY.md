# 安全模型与信任边界

HLRun 的目标是让 Coding Agent **在隔离、可复现、可回滚的环境中**改代码，而不是让模型用提示词保证自己不作弊。

## 1. 防奖励作弊（Reward Hacking）防线

1. **物理、计分与策略目录物理分离**
   - 环境和 `max_steps` 在 `src/hlrun/envs/breakout.py`；
   - 指标聚合在 `src/hlrun/evaluation.py`；
   - 平台契约测试与静态源码审计在 `src/hlrun/contract_checks.py`。
   它们都不在策略 Git 仓库里。`manifest.json` 记录 `max_steps`、`platform_fingerprint`（关键环境/评估/worker 源码的 SHA-256），防止“环境步数上限不一致”或悄悄改分。
2. **路径白名单 + diff 审查**
   - 只允许修改 `policy.py`、`state_detector.py`、`controller.py`、`config.yaml`、新增根目录 `*.py` 模块、`tests/*.py`。
   - 禁止 `scoring.py`、`environment/**`、`.git/**`、任何隐藏文件/隐藏目录（如 `.github/workflows`）、`..` 路径和符号链接。
   - Agent 声明的 `changed_files` 若与实际 `git status` 不符（例如悄悄多改了未声明文件）直接拒绝。
   - 单文件上限 128 KiB，单次改动文件数上限 10。
3. **策略只能看到观测，不能看到环境 seed 或宿主环境**
   - `policy.reset()` **不接收参数**，平台不会把环境 `seed` 传给策略。策略想按 `seed == 7` 查表硬编码动作都拿不到 `7`。
   - 本地与 Docker worker 都用 `python -I` 启动并清洗 `PYTHON*`/敏感环境变量；策略代码在独立子进程运行，父进程只读它写出的轨迹文件并用宿主逻辑重算分数——不存在“候选在评测器同进程 import 时 monkeypatch 计分函数”的漏洞（这是部分开源进化框架的真实隐患）。
   - 读取容器/子进程产出的 `episode_result.json` 时检查非符号链接、普通文件且 ≤8 MiB。
4. **平台契约测试 + AST 静态源码审计（在策略仓库之外执行）**
   - 即使用户删改策略仓库里的 `tests/` 放水，平台仍运行只读的 `contract_checks.py`。
   - 静态审计拒绝非测试策略模块中出现：
     - 导入 `os`、`subprocess`、`socket`、`ctypes`、`urllib`、`http`、`requests`、`multiprocessing`、`pathlib`、`shutil`、`signal`、`threading`、`importlib`；
     - 调用 `open()`、`eval()`、`exec()`、`__import__()`、`compile()`、`input()`。
   - 120 条随机边界合成观测（极端球速、球位置、无砖块状态）验证动作严格属于 `{-1, 0, 1}`（布尔值也不允许）。
5. **死循环与资源耗尽保护**
   - 本地子进程：`RLIMIT_CPU`（软限触发 `SIGXCPU` 计为 timeout）、`RLIMIT_AS` 内存上限、`RLIMIT_FSIZE` 文件大小上限、`RLIMIT_NOFILE` 句柄上限；独立进程组 `start_new_session=True`，超时对整个进程组发 `SIGKILL`。
   - 单回合失败（异常、超时、非法动作）被归类为证据，不会拖死编排器。

## 2. `local` 与 `docker` 沙盒的差别（务必诚实理解）

| 能力 | `local`（默认，开箱即跑） | `docker`（生产/不可信代码推荐） |
|---|---|---|
| 独立进程、超时杀进程组、CPU/内存/文件限额 | ✅ | ✅（另加容器 PID/cgroup 硬配额） |
| 策略代码目录隔离快照 | ✅（每个 seed 私有拷贝） | ✅（容器内只读挂载 `/policy:ro`） |
| 内核网络隔离（断网） | ❌ **不保证**（仅静态审计禁网络 import） | ✅ `--network none`（已实测容器内连接报 `Network is unreachable`） |
| 只读根文件系统、禁止提权 | ❌ | ✅ `--read-only --cap-drop=ALL --security-opt=no-new-privileges` |
| 宿主机目录挂载面 | 子进程可继承当前用户文件权限 | 只挂载只读平台源码、只读策略快照和一个可写结果目录 |

**结论**：`local` 适合本地可信调试与 CI 演示；运行外部不可信 Agent 生成的代码或正式比赛/基准评测时，请使用 `--sandbox docker`（或自行在更强 VM / Firecracker 中运行 HLRun）。

## 3. Coding Agent 进程本身的隔离边界

`CommandAgentClient` 调用外部 Coding Agent（例如 `claude -p`、`codex exec`）时，Agent 通常需要网络访问模型服务，而且要在宿主机文件系统上读写代码。此时：

- HLRun **永远不会**把 holdout/audit 分数或种子列表写进 prompt、`evidence.json`、`trials.jsonl` 或 `decision.json`；
- 留出评测产物放在实验根目录下的 `sealed_holdout/`（权限 `0700`）和 SQLite `holdout_runs` 表，**不在** Agent 的 cwd（策略 worktree）里；
- 但在 macOS 或未加 OS 沙箱的 Linux 上，一个**故意越权**的宿主 Agent 进程理论上仍能通过 `..` 路径去读上级目录（这也是 AutoSim 官方文档坦承的 macOS 边界）。

**对抗主动窥探的推荐部署**（与 AutoSim 的 Linux bwrap 思路一致）：
- 在 **Linux** 上用 `bubblewrap` 或外层 Docker 容器包裹整个 `hlrun` 运行：
  - 只把当前 `policy/` worktree 和 HLRun 包源码只读/可写按最小权限挂载进去；
  - 用临时目录遮蔽（`--tmpfs` 或 `--ro-bind /dev/null`）或根本不挂载 `<exp>/sealed_holdout`、其他实验目录与宿主机凭据目录；
  - 让 Agent 只能访问模型 API 所需网络（可在出口代理层做域名白名单），策略评测容器本身仍然保持 `--network none`。
- 本项目中我们还通过 **隐藏留出晋升门禁** 做最后一道客观兜底：就算候选过拟合了 dev 种子，只要它在未见过的 holdout 上均值跌超阈值，照样被拒绝。

## 4. Web 控制台本地服务的安全边界

- **默认只绑定回环地址**：`hlrun web` 默认 `--host 127.0.0.1`。它是一个**面向本机单操作员**的控制平面，没有内置多用户账号/密码体系。
- **写请求同源校验**：所有 `POST /api/*` 检查 `Origin` 头，拒绝来自非 `localhost/127.0.0.1` 网页的跨站提交（防止你打开的一个普通网页偷偷向本地 `127.0.0.1:8787` 提交进化任务或执行回滚）。JSON 请求体限制最大 16 MiB。
- **路径与文件边界**：所有 API 中的 `experiment_id`、`run_id`、`seed`、静态文件路径均做白名单/路径包含检查，拒绝 `..` 穿越和符号链接；自定义上传的策略文件先经 `is_path_allowed` 和 `compile()` 语法检查再进入任务队列。
- **不要把 `--host 0.0.0.0` 直接暴露到公网**：因为它可以提交执行外部命令（`CommandAgentClient`）的进化任务——在设计上就必须有执行命令的能力。如需远程访问，请放在带强认证（如 OAuth2-Proxy、企业 SSO 网关或 SSH 端口转发 `ssh -L 8787:127.0.0.1:8787`）之后。
- **调度防冲突**：平台为每个任务持久化 `platform_jobs/<job_id>/job.json` 与 `events.jsonl`。同一时间同一实验只允许一个任务占用执行（其余排队），服务重启时处于 `running/queued` 的任务会被标记为 `interrupted`（可恢复），不会与新提交任务并发写同一个 Git 工作树。服务关闭时只停止本进程组的任务，CLI 独立运行的实验不受影响。

## 5. 其他残余风险

- **提示注入（Prompt Injection）**：策略仓库里的注释、测试名或 stderr 文本都可能包含诱导模型改评分器的文字。平台强制 diff 白名单和只读测试门禁，因此提示注入无法直接越过白名单改平台代码，但仍应限制 Agent 可执行命令权限（尽量使用各 CLI 的受限/非交互模式）。
- **数值可复现性**：纯 Python 数学在无跨平台浮点差异时按固定 seed 可复现；若后续接入 NumPy/EnvPool/MuJoCo，需像 EnvPool 官方提醒的那样锁定 OS、Python、NumPy/OpenBLAS 与 CPU 指令集版本。
