"""Persistent background job queue, concurrency governance, SSE event fan-out."""

from __future__ import annotations

import json
import queue
import shutil
import tempfile
import threading
import time
import traceback
import uuid
from collections import deque
from datetime import datetime
from pathlib import Path
from typing import Any

from ..agent import CommandAgentClient, DemoAgent
from ..orchestrator import ExperimentManager
from ..report import write_reports
from ..sandbox import SandboxConfig
from ..versioning import PolicyRepo, is_path_allowed

ACTIVE_STATES = ("queued", "running", "cancelling")


def _now() -> str:
    return datetime.now().isoformat(timespec="milliseconds")


def _human_line(ev: dict[str, Any]) -> str | None:
    t = ev.get("type")
    if t == "iteration_start":
        return f"▶ 第 {ev['iteration']}/{ev['max_iterations']} 轮开始（父代 {ev['parent_version']}，并行分支 {ev['branches']}）"
    if t == "branch_proposing":
        return f"  · 分支 {ev['branch_index'] + 1}：Coding Agent 正在分析证据并修改代码…"
    if t == "branch_proposed":
        return f"  ✎ 分支 {ev['branch_index'] + 1} 提案 [{ev.get('change_type')}] {ev.get('signature')}：{ev.get('hypothesis', '')[:120]}"
    if t == "branch_converged":
        return f"  · 分支 {ev['branch_index'] + 1} 报告搜索收敛（无更多提案）"
    if t == "branch_agent_error":
        return f"  ✗ 分支 {ev['branch_index'] + 1} Agent 调用失败：{ev.get('error', '')[:200]}"
    if t == "preflight":
        return f"  {'✓' if ev.get('ok') else '✗'} 分支 {ev['branch_index'] + 1} 变更预检{'通过' if ev.get('ok') else '未通过'}：{ev.get('reason')}"
    if t == "branch_tests_start":
        return f"  · 分支 {ev['branch_index'] + 1} 运行仓库单测 + 平台契约审计…"
    if t == "branch_tests_done":
        return f"  {'✓' if ev.get('passed') else '✗'} 分支 {ev['branch_index'] + 1} 测试{'通过' if ev.get('passed') else '未通过'}"
    if t == "episodes_start":
        return f"  · 开始 {ev.get('split', 'dev')} 评估：{ev.get('count')} 个固定种子"
    if t == "seed_completed":
        tag = f"b{ev['branch_index'] + 1}" if "branch_index" in ev else "eval"
        return f"    [{tag}] seed {ev['seed']} → score={ev['score']} ({ev['reason']}) [{ev['completed']}/{ev['total']}]"
    if t == "gate_decision":
        acc = ev.get("accepted")
        if acc:
            return f"✔ 第 {ev['iteration']} 轮门禁通过 → 新版本 {ev.get('version_tag')}（当前 champion: {ev.get('champion_version')}）"
        return f"✘ 第 {ev['iteration']} 轮未晋升（已自动回滚）：{ev.get('reason', '')[:160]}"
    if t == "cancelled":
        return f"⏹ 任务已在第 {ev.get('iteration')} 轮取消并回滚到 champion"
    if t == "improve_finished":
        return f"■ 进化结束：{ev.get('stop_reason')}，当前 champion={ev.get('champion_version')}，完成 {ev.get('iterations_run')} 轮"
    if t in ("job_created", "experiment_created", "job_status"):
        return None
    return None


class JobManager:
    """Bounded-concurrency FIFO scheduler with per-experiment serialization.

    Mutating jobs on the same experiment never run concurrently. Every job
    persists metadata and an append-only event log under `<root>/platform_jobs/`.
    """

    def __init__(self, manager: ExperimentManager, max_concurrent: int = 2):
        self.mgr = manager
        self.max_concurrent = max(1, int(max_concurrent))
        self.jobs_dir = manager.root / "platform_jobs"
        self.jobs_dir.mkdir(parents=True, exist_ok=True)
        self._lock = threading.RLock()
        self._jobs: dict[str, dict[str, Any]] = {}
        self._cancel_events: dict[str, threading.Event] = {}
        self._pending: deque[str] = deque()
        self._active_exp_keys: set[str] = set()
        self._job_exp_key: dict[str, str] = {}
        self._subscribers: list[queue.Queue] = []
        self._runtime_secrets: dict[str, str | None] = {}
        self._stopping = threading.Event()
        self._load_from_disk()
        self._dispatcher = threading.Thread(target=self._dispatch_loop, name="hlrun-dispatcher", daemon=True)
        self._dispatcher.start()

    # ------------------------------------------------------------------
    # Persistence helpers
    # ------------------------------------------------------------------
    def _job_dir(self, job_id: str) -> Path:
        return self.jobs_dir / job_id

    def _save(self, job: dict[str, Any]) -> None:
        d = self._job_dir(job["job_id"])
        d.mkdir(parents=True, exist_ok=True)
        tmp = d / "job.json.tmp"
        tmp.write_text(json.dumps(job, ensure_ascii=False, indent=2, default=str), encoding="utf-8")
        tmp.replace(d / "job.json")

    def _load_from_disk(self) -> None:
        for d in sorted(self.jobs_dir.glob("job-*")):
            f = d / "job.json"
            if not f.exists():
                continue
            try:
                job = json.loads(f.read_text(encoding="utf-8"))
            except Exception:
                continue
            if job.get("status") in ACTIVE_STATES:
                job["status"] = "interrupted"
                job["resumable"] = True
                job["finished_at"] = _now()
                job.setdefault("error", None)
                job["message"] = "平台服务曾重启，任务已中断；已保存的版本与账本完好，可点击“恢复任务”继续。"
                self._save(job)
            seq = 0
            ev_file = d / "events.jsonl"
            if ev_file.exists():
                with ev_file.open("r", encoding="utf-8") as fh:
                    for line in fh:
                        try:
                            seq = max(seq, int(json.loads(line).get("seq", 0)))
                        except Exception:
                            continue
            job["_last_seq"] = seq
            self._jobs[job["job_id"]] = job

    # ------------------------------------------------------------------
    # Pub/sub
    # ------------------------------------------------------------------
    def subscribe(self, maxsize: int = 500) -> queue.Queue:
        q: queue.Queue = queue.Queue(maxsize=maxsize)
        with self._lock:
            self._subscribers.append(q)
        return q

    def unsubscribe(self, q: queue.Queue) -> None:
        with self._lock:
            if q in self._subscribers:
                self._subscribers.remove(q)

    def _broadcast(self, payload: dict[str, Any]) -> None:
        with self._lock:
            subs = list(self._subscribers)
        for q in subs:
            try:
                q.put_nowait(payload)
            except queue.Full:
                pass

    def _append_event(self, job: dict[str, Any], ev: dict[str, Any]) -> dict[str, Any]:
        seq = int(job.get("_last_seq", 0)) + 1
        job["_last_seq"] = seq
        rec = {"seq": seq, "ts": datetime.now().isoformat(timespec="milliseconds"), **ev}
        jdir = self._job_dir(job["job_id"])
        jdir.mkdir(parents=True, exist_ok=True)
        with (jdir / "events.jsonl").open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(rec, ensure_ascii=False, default=str) + "\n")
        return rec

    def _update_progress(self, job: dict[str, Any], ev: dict[str, Any]) -> None:
        prog = job.setdefault("progress", {})
        t = ev.get("type")
        max_iter = max(1, int(prog.get("max_iterations") or 1))
        it = int(ev.get("iteration") or prog.get("iteration") or 0)
        if "max_iterations" in ev:
            prog["max_iterations"] = ev["max_iterations"]
            max_iter = max(1, int(ev["max_iterations"]))
        line = _human_line(ev)
        if line:
            lines = job.setdefault("log_lines", [])
            lines.append(line)
            del lines[:-300]
        if t == "iteration_start":
            prog.update({"stage": "proposal", "iteration": it, "percent": round((it - 1) / max_iter * 100, 1), "message": f"第 {it}/{max_iter} 轮：生成候选提案"})
        elif t == "branch_proposed":
            prog.update({"stage": "proposal", "message": f"分支 {ev['branch_index'] + 1} 已提交提案 {ev.get('signature')}"})
        elif t == "preflight":
            prog.update({"stage": "preflight", "message": f"分支 {ev['branch_index'] + 1} 预检{'通过' if ev.get('ok') else '未通过'}"})
        elif t == "branch_tests_start":
            prog.update({"stage": "tests", "message": f"分支 {ev['branch_index'] + 1} 单元与契约测试…", "percent": round((it - 0.85) / max_iter * 100, 1)})
        elif t == "branch_tests_done":
            prog["message"] = f"分支 {ev['branch_index'] + 1} 测试{'通过' if ev.get('passed') else '未通过'}"
        elif t == "episodes_start":
            prog.update({"stage": f"evaluate_{ev.get('split', 'dev')}", "seeds_completed": 0, "seeds_total": ev.get("count", 0), "message": f"{ev.get('split', 'dev')} 评估进行中 (0/{ev.get('count', 0)})"})
        elif t == "seed_completed":
            done, total = ev.get("completed", 0), max(1, ev.get("total", 1))
            frac = 0.6 if ev.get("split") == "dev" else 0.5
            base_pct = (it - 0.75) / max_iter * 100
            prog.update({
                "seeds_completed": done, "seeds_total": total,
                "percent": round(min(99.0, base_pct + frac * (done / total) * 100), 1),
                "message": f"{ev.get('split', 'dev')} seed {ev['seed']} 得分 {ev['score']} ({done}/{total})",
            })
        elif t == "gate_decision":
            decisions = job.setdefault("decisions", [])
            decisions.append({
                "iteration": it, "accepted": ev.get("accepted"), "version_tag": ev.get("version_tag"),
                "champion_version": ev.get("champion_version"), "reason": ev.get("reason"), "branches": ev.get("branches"),
            })
            del decisions[:-50]
            prog.update({
                "iteration": it, "percent": round(it / max_iter * 100, 1),
                "champion_version": ev.get("champion_version"),
                "message": f"第 {it} 轮完成 → champion {ev.get('champion_version')}",
            })

    def _on_progress(self, job_id: str, ev: dict[str, Any]) -> None:
        with self._lock:
            job = self._jobs.get(job_id)
            if job is None:
                return
            self._update_progress(job, ev)
            rec = self._append_event(job, ev)
            self._save(job)
        self._broadcast({"type": "job_event", "job_id": job_id, "job_status": job.get("status"), "experiment_id": job.get("experiment_id"), "event": rec})

    def _set_status(self, job: dict[str, Any], status: str, **fields) -> None:
        job["status"] = status
        job.update(fields)
        with self._lock:
            self._save(job)
        self._broadcast({"type": "job_status", "job_id": job["job_id"], "job_status": status, "experiment_id": job.get("experiment_id"), "status_data": {k: job.get(k) for k in ("status", "experiment_id", "champion_version", "error", "message", "duration_sec")}})

    # ------------------------------------------------------------------
    # Public API
    # ------------------------------------------------------------------
    def submit(self, kind: str, label: str, experiment_ref: str | None = None, params: dict[str, Any] | None = None) -> dict[str, Any]:
        params = dict(params or {})
        runtime_api_key = params.pop("api_key", None)
        exp_key = None
        experiment_id = None
        if kind in ("improve", "evaluate"):
            exp_dir = self.mgr.resolve_experiment(experiment_ref or params.get("experiment_id") or "latest")
            experiment_id = exp_dir.name
            exp_key = experiment_id
            params["experiment_id"] = experiment_id
            params["experiment_dir"] = str(exp_dir)
        else:
            # New experiment jobs are independent of each other.
            exp_key = f"new:{label}:{time.time()}"

        job_id = datetime.now().strftime("job-%Y%m%d-%H%M%S-") + uuid.uuid4().hex[:5]
        cancel_event = threading.Event()
        job = {
            "job_id": job_id,
            "type": kind,
            "label": label,
            "experiment_id": experiment_id,
            "status": "queued",
            "created_at": _now(),
            "started_at": None,
            "finished_at": None,
            "duration_sec": None,
            "resumable": False,
            "cancel_requested": False,
            "params_public": {k: v for k, v in params.items() if k != "experiment_dir" and k != "policy_files"},
            "progress": {"percent": 0.0, "stage": "queued", "message": "等待调度", "max_iterations": params.get("max_iterations", 0)},
            "log_lines": [],
            "decisions": [],
            "result": None,
            "error": None,
            "message": "已加入任务队列",
            "_last_seq": 0,
        }
        with self._lock:
            self._jobs[job_id] = job
            self._cancel_events[job_id] = cancel_event
            if runtime_api_key:
                self._runtime_secrets[job_id] = runtime_api_key
            self._job_exp_key[job_id] = exp_key
            self._pending.append(job_id)
            self._save(job)
            self._append_event(job, {"type": "job_created", "status": "queued"})
        self._broadcast({"type": "job_status", "job_id": job_id, "job_status": "queued", "experiment_id": experiment_id, "status_data": self.public_job(job)})
        return self.public_job(job)

    @staticmethod
    def public_job(job: dict[str, Any]) -> dict[str, Any]:
        return {k: v for k, v in job.items() if not k.startswith("_")}

    def list_jobs(self) -> list[dict[str, Any]]:
        with self._lock:
            jobs = sorted(self._jobs.values(), key=lambda j: (j["created_at"], j["job_id"]), reverse=True)
            return [self.public_job(j) for j in jobs]

    def get_job(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            return self.public_job(job) if job else None

    def get_events(self, job_id: str, after_seq: int = 0) -> list[dict[str, Any]]:
        path = self._job_dir(job_id) / "events.jsonl"
        if not path.exists():
            return []
        out = []
        with path.open("r", encoding="utf-8") as fh:
            for line in fh:
                try:
                    rec = json.loads(line)
                    if int(rec.get("seq", 0)) > after_seq:
                        out.append(rec)
                except json.JSONDecodeError:
                    continue
        return out[-1000:]

    def cancel(self, job_id: str) -> dict[str, Any] | None:
        with self._lock:
            job = self._jobs.get(job_id)
            if not job:
                return None
            if job["status"] not in ACTIVE_STATES:
                return self.public_job(job)
            job["cancel_requested"] = True
            job["resumable"] = True
            cancel_ev = self._cancel_events.get(job_id)
            if cancel_ev:
                cancel_ev.set()
            if job_id in self._pending:
                self._pending.remove(job_id)
                job["status"] = "cancelled"
                job["finished_at"] = _now()
                job["message"] = "排队中取消，未执行任何实验"
                self._save(job)
                self._broadcast({"type": "job_status", "job_id": job_id, "job_status": "cancelled", "experiment_id": job.get("experiment_id"), "status_data": self.public_job(job)})
            else:
                job["status"] = "cancelling"
                job["message"] = "正在取消：终止运行中的策略子进程并回滚工作树…"
                self._save(job)
            return self.public_job(job)

    def resume(self, job_id: str) -> dict[str, Any]:
        with self._lock:
            orig = self._jobs.get(job_id)
            if not orig:
                raise KeyError(f"Job {job_id} not found")
            if orig["status"] in ACTIVE_STATES:
                raise ValueError("Cannot resume a job that is still active")
            if not orig.get("experiment_id"):
                # A create job interrupted before experiment creation: replay create params.
                raise ValueError("Original experiment was not created; please submit a new experiment")
            exp_id = orig["experiment_id"]
            # For create_and_evolve jobs resume as improve; for improve resume as improve; for failed evaluate resume as evaluate.
            kind = orig["type"] if orig["type"] == "evaluate" else "improve"
            params = dict(orig.get("params_public") or {})
            params.pop("experiment_id", None)
            params["max_iterations"] = int(params.get("max_iterations") or 3)
            params["_resume_of"] = job_id
            label = f"恢复任务（来自 {orig['label']}）"
        new_job = self.submit(kind, label, experiment_ref=exp_id, params=params)
        with self._lock:
            self._jobs[new_job["job_id"]]["resumed_from"] = job_id
            self._save(self._jobs[new_job["job_id"]])
        return new_job

    def active_jobs_for_experiment(self, exp_id: str) -> list[dict[str, Any]]:
        with self._lock:
            return [
                self.public_job(j) for j in self._jobs.values()
                if j.get("experiment_id") == exp_id and j["status"] in ACTIVE_STATES
            ]  # includes queued jobs for the experiment

    def jobs_for_experiment(self, exp_id: str) -> list[dict[str, Any]]:
        with self._lock:
            jobs = [j for j in self._jobs.values() if j.get("experiment_id") == exp_id]
            return [self.public_job(j) for j in sorted(jobs, key=lambda x: (x["created_at"], x["job_id"]), reverse=True)]

    def close(self) -> None:
        self._stopping.set()
        with self._lock:
            subs = list(self._subscribers)
            running = [jid for jid, j in self._jobs.items() if j["status"] in ("running", "cancelling")]
            for jid in running:
                ev = self._cancel_events.get(jid)
                if ev:
                    ev.set()
        for q in subs:
            try:
                q.put_nowait({"type": "shutdown"})
            except queue.Full:
                pass
        self._dispatcher.join(timeout=3)

    # ------------------------------------------------------------------
    # Scheduler loop & worker
    # ------------------------------------------------------------------
    def _dispatch_loop(self) -> None:
        while not self._stopping.is_set():
            to_start = None
            with self._lock:
                for jid in list(self._pending):
                    running_count = sum(1 for j in self._jobs.values() if j["status"] in ("running", "cancelling"))
                    if running_count >= self.max_concurrent:
                        break
                    exp_key = self._job_exp_key.get(jid, "")
                    job = self._jobs[jid]
                    if job["status"] != "queued":
                        try:
                            self._pending.remove(jid)
                        except ValueError:
                            pass
                        continue
                    if exp_key in self._active_exp_keys:
                        continue
                    self._pending.remove(jid)
                    self._active_exp_keys.add(exp_key)
                    to_start = jid
                    break
            if to_start:
                threading.Thread(target=self._run_job, args=(to_start,), name=f"worker-{to_start[-6:]}", daemon=True).start()
            else:
                time.sleep(0.1)

    def _build_client(self, params: dict[str, Any], job_id: str | None = None):
        agent_kind = params.get("agent", "demo")
        if agent_kind == "api":
            from ..openai_agent import OpenAICompatAgent
            secret_key = self._runtime_secrets.get(job_id) if job_id else None
            return OpenAICompatAgent(
                model=params.get("api_model") or "deepseek-chat",
                base_url=params.get("api_base_url") or None,
                api_key=secret_key,
                api_key_env=params.get("api_key_env") or "OPENAI_API_KEY",
                temperature=float(params.get("api_temperature", 0.4)),
                timeout_sec=float(params.get("api_timeout_sec", 300.0)),
                input_price_per_1m=params.get("input_price_per_1m"),
                output_price_per_1m=params.get("output_price_per_1m"),
                max_test_repairs=int(params.get("max_test_repairs", 1)),
            )
        if agent_kind == "session":
            from ..session_agent import ExternalSessionAgent
            sdir = params.get("session_dir") or str(self.mgr.root / "hl_sessions" / f"job-{int(time.time())}")
            return ExternalSessionAgent(sdir, timeout_sec=float(params.get("session_timeout_sec", 1800.0)))
        if agent_kind == "command":
            cmd = (params.get("command") or "").strip()
            if not cmd:
                raise ValueError("Agent type is 'command' but command is empty")
            return CommandAgentClient(cmd, timeout_sec=float(params.get("agent_timeout_sec", 900.0)))
        return DemoAgent()

    def _run_job(self, job_id: str) -> None:
        with self._lock:
            job = self._jobs[job_id]
            exp_key = self._job_exp_key[job_id]
            cancel_event = self._cancel_events[job_id]
            started = time.monotonic()
            if cancel_event.is_set():
                job["status"] = "cancelled"
                job["finished_at"] = _now()
                self._save(job)
                self._active_exp_keys.discard(exp_key)
                return
            job["started_at"] = _now()
        self._set_status(job, "running", message="任务开始执行")

        progress_cb = lambda ev: self._on_progress(job_id, ev)
        exp_dir_for_cleanup: Path | None = None

        try:
            kind = job["type"]
            params = dict(job["params_public"])
            job_exp_dir = self.mgr.resolve_experiment(job["experiment_id"]) if job.get("experiment_id") else None
            exp_dir_for_cleanup = job_exp_dir
            sandbox_override = None
            if params.get("sandbox"):
                m = {}
                if kind in ("create", "create_and_evolve"):
                    base = dict((params.get("create") or {}).get("sandbox_config") or {})
                else:
                    if job_exp_dir:
                        m = json.loads((job_exp_dir / "manifest.json").read_text(encoding="utf-8"))
                    base = dict(m.get("sandbox", {}))
                base["backend"] = params["sandbox"]
                if params.get("image"):
                    base["image"] = params["image"]
                sandbox_override = SandboxConfig(**base)

            if kind in ("create", "create_and_evolve"):
                create_params = params.get("create") or {}
                policy_files = params.get("policy_files")
                uploaded_dir = None
                if policy_files:
                    uploaded_dir = Path(tempfile.mkdtemp(prefix=f"hlrun-policy-{job_id}-"))
                    for rel, content in policy_files.items():
                        if not is_path_allowed(rel):
                            raise ValueError(f"Initial policy file path not allowed: {rel}")
                        target = uploaded_dir / rel
                        target.parent.mkdir(parents=True, exist_ok=True)
                        target.write_text(str(content), encoding="utf-8")
                try:
                    info = self.mgr.create(
                        env_name=create_params.get("env", "breakout"),
                        policy_dir=uploaded_dir,
                        seeds=create_params.get("seeds"),
                        holdout_seeds=[] if create_params.get("disable_holdout") else create_params.get("holdout_seeds"),
                        audit_seeds=create_params.get("audit_seeds"),
                        sandbox_config=sandbox_override or SandboxConfig(**(create_params.get("sandbox_config") or {})),
                        max_steps=create_params.get("max_steps"),
                        min_mean_delta=create_params.get("min_mean_delta"),
                        std_penalty=float(create_params.get("std_penalty", 0.0)),
                        max_worst_regression=create_params.get("max_worst_regression"),
                        max_holdout_regression=create_params.get("max_holdout_regression"),
                        check_holdout=not create_params.get("disable_holdout", False),
                        max_env_steps=int(create_params.get("max_env_steps") or 10_000_000),
                        max_api_cost_usd=create_params.get("max_api_cost_usd"),
                        max_workers=int(create_params.get("max_workers", 4)),
                        experiment_id=create_params.get("name") or None,
                        constraints=create_params.get("constraints"),
                        task_spec=create_params.get("task_spec"),
                        progress_callback=progress_cb,
                        cancel_event=cancel_event,
                    )
                finally:
                    if uploaded_dir:
                        shutil.rmtree(uploaded_dir, ignore_errors=True)
                exp_dir_for_cleanup = Path(info["experiment_dir"])
                with self._lock:
                    job["experiment_id"] = info["experiment_id"]
                    self._job_exp_key[job_id] = info["experiment_id"]
                self._save(job)
                self._broadcast({"type": "job_status", "job_id": job_id, "job_status": "running", "experiment_id": job["experiment_id"], "status_data": self.public_job(job)})
                write_reports(exp_dir_for_cleanup)
                if cancel_event.is_set():
                    job["result"] = {"baseline": info["baseline"], "champion_version": "v1"}
                    self._set_status(job, "cancelled", finished_at=_now(), duration_sec=round(time.monotonic() - started, 3), message="基线已创建，任务随后被取消", resumable=True)
                    return

                max_iterations = int(params.get("max_iterations", 0))
                if max_iterations > 0:
                    client = self._build_client(params, job_id=job_id)
                    result = self.mgr.improve(
                        str(exp_dir_for_cleanup), agent_client=client,
                        max_iterations=max_iterations,
                        branches=int(params.get("branches", 1)),
                        parent_strategy=params.get("parent_strategy", "best"),
                        sandbox_config=sandbox_override,
                        smoke_seeds_count=int(params.get("smoke_seeds", 0)),
                        progress_callback=progress_cb, cancel_event=cancel_event,
                        constraints=(params.get("constraints") if params.get("constraints") is not None else None),
                    )
                else:
                    result = {"stop_reason": "baseline_only", "champion_version": "v1", "iterations_run": 0, "total_environment_steps": 0, "total_api_cost_usd": 0.0}
                write_reports(exp_dir_for_cleanup)
                result["baseline"] = info["baseline"]
                job["result"] = result
                cancelled = result.get("stop_reason") == "cancelled" or cancel_event.is_set()
                status = "cancelled" if cancelled else "succeeded"
                msg = f"完成：champion={result.get('champion_version')}（停止原因 {result.get('stop_reason')}）"
                self._set_status(job, status, finished_at=_now(), duration_sec=round(time.monotonic() - started, 3), message=msg, resumable=True)

            elif kind == "improve":
                exp_dir = self.mgr.resolve_experiment(job["experiment_id"])
                exp_dir_for_cleanup = exp_dir
                client = self._build_client(params, job_id=job_id)
                result = self.mgr.improve(
                    str(exp_dir), agent_client=client,
                    max_iterations=int(params.get("max_iterations", 3)),
                    branches=int(params.get("branches", 1)),
                    parent_strategy=params.get("parent_strategy", "best"),
                    sandbox_config=sandbox_override,
                    smoke_seeds_count=int(params.get("smoke_seeds", 0)),
                    progress_callback=progress_cb, cancel_event=cancel_event,
                    constraints=(params.get("constraints") if params.get("constraints") is not None else None),
                )
                write_reports(exp_dir)
                job["result"] = result
                cancelled = result.get("stop_reason") == "cancelled" or cancel_event.is_set()
                self._set_status(
                    job, "cancelled" if cancelled else "succeeded",
                    finished_at=_now(), duration_sec=round(time.monotonic() - started, 3),
                    message=f"停止原因：{result.get('stop_reason')} · 当前 champion {result.get('champion_version')}",
                    resumable=True,
                )

            elif kind == "evaluate":
                exp_dir = self.mgr.resolve_experiment(job["experiment_id"])
                exp_dir_for_cleanup = exp_dir
                ref = params.get("ref", "latest")
                split = params.get("split", "dev")
                result = self.mgr.run_evaluation(
                    str(exp_dir), ref=ref, split=split, sandbox_config=sandbox_override,
                    progress_callback=progress_cb, cancel_event=cancel_event,
                )
                write_reports(exp_dir)
                clean_result = {k: v for k, v in result.items() if k not in ("_experiment_path", "episodes")}
                job["result"] = clean_result
                cancelled = result.get("cancelled") or cancel_event.is_set()
                self._set_status(
                    job, "cancelled" if cancelled else "succeeded",
                    finished_at=_now(), duration_sec=round(time.monotonic() - started, 3),
                    message=f"评估完成：score_mean={result.get('score_mean')} · {split}",
                    resumable=False,
                )
            else:
                raise ValueError(f"Unknown job kind: {kind}")
        except Exception as exc:
            trace = traceback.format_exc()
            (self._job_dir(job_id) / "traceback.txt").write_text(trace, encoding="utf-8")
            job["error"] = f"{type(exc).__name__}: {exc}"
            self._set_status(job, "failed", finished_at=_now(), duration_sec=round(time.monotonic() - started, 3), message=f"任务异常：{job['error'][:200]}", resumable=bool(job.get("experiment_id")))
        finally:
            with self._lock:
                self._runtime_secrets.pop(job_id, None)
            if exp_dir_for_cleanup and (exp_dir_for_cleanup / "policy" / ".git").exists():
                try:
                    PolicyRepo(exp_dir_for_cleanup / "policy").checkout_ref("champion")
                    write_reports(exp_dir_for_cleanup)
                except Exception:
                    pass
            with self._lock:
                self._active_exp_keys.discard(exp_key)
                if cancel_event.is_set() and self._jobs.get(job_id, {}).get("status") not in ("cancelled",):
                    # Late cancellation after successful gate should stay cancelled only if worker marked it.
                    pass
