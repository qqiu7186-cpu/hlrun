"""Experiment lifecycle orchestration: create, evaluate, evolve, branch, rollback."""

from __future__ import annotations

import hashlib
import json
import math
import os
import random
import re
import shutil
import statistics
import subprocess
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime
from pathlib import Path
from typing import Any

from .agent import AgentCancelled, AgentClient, CommandAgentClient, DemoAgent, NoMoreProposals
from .complexity import analyze_policy
from .evaluation import compare_metrics, evaluate_policy
from .evidence import build_evidence, write_evidence
from .ledger import Ledger
from .sandbox import SRC_ROOT, CommandOutcome, SandboxConfig, SandboxExecutor
from .versioning import PolicyRepo
from .task_spec import (
    compute_fitness, normalize_task_spec,
    resolve_python_executable_for_env, template_dir_for_spec,
)

DEFAULT_DEV_SEEDS = list(range(1, 11))
DEFAULT_HOLDOUT_SEEDS = list(range(1000, 1010))
DEFAULT_AUDIT_SEEDS = list(range(2000, 2010))
HIGHER_IS_BETTER_KEYS = ("score_mean", "score_std", "score_worst", "success_rate", "timeout_rate")


def parse_seeds(text: str | list[int] | None, default: list[int]) -> list[int]:
    if text is None:
        return list(default)
    if isinstance(text, list):
        return [int(s) for s in text]
    result: list[int] = []
    for part in text.split(","):
        part = part.strip()
        if not part:
            continue
        if ".." in part:
            a, b = part.split("..", 1)
            result.extend(range(int(a), int(b) + 1))
        else:
            result.append(int(part))
    if not result:
        raise ValueError("Seed list must contain at least one integer")
    if len(set(result)) != len(result):
        raise ValueError(f"Seed list contains duplicates: {result}")
    return result


def platform_fingerprint() -> str:
    names = ["envs/base.py", "envs/breakout.py", "envs/ant.py", "evaluation.py", "contract_checks.py", "worker.py"]
    h = hashlib.sha256()
    for rel in names:
        p = SRC_ROOT / "hlrun" / rel
        h.update(rel.encode("utf-8") + b"\0" + (p.read_bytes() if p.exists() else b"missing") + b"\0")
    return h.hexdigest()[:16]


def _tail(text: str, limit: int = 1800) -> str:
    return text if len(text) <= limit else f"{text[:400]}\n...[trimmed]...\n{text[-(limit - 400):]}"


def _read_tail(path_str: str, limit: int = 1800) -> str:
    p = Path(path_str) if path_str else None
    if p and p.exists() and p.is_file() and not p.is_symlink():
        return _tail(p.read_text(encoding="utf-8", errors="replace"), limit)
    return ""


def run_tests_gate(sandbox: SandboxExecutor, snapshot: Path, work_dir: Path, env_name: str = "breakout") -> tuple[bool, str]:
    unit = sandbox.run_policy_tests(snapshot, work_dir)
    contract = sandbox.run_contract_checks(snapshot, work_dir, env_name=env_name)
    passed = (
        unit.returncode == 0 and not unit.timed_out
        and contract.returncode == 0 and not contract.timed_out
    )
    if passed:
        return True, "unit and contract tests passed"
    feedback = (
        f"unit tests rc={unit.returncode} timed_out={unit.timed_out}:\n"
        + _read_tail(unit.stderr_path, 1200)
        + "\n"
        + _read_tail(unit.stdout_path, 800)
        + f"\ncontract checks rc={contract.returncode} timed_out={contract.timed_out}:\n"
        + _read_tail(contract.stderr_path, 1200)
    )
    return False, _tail(feedback, 3200)


def _diff_identifier(worktree: Path, repo: PolicyRepo) -> str:
    diff = subprocess.run(["git", "diff", "HEAD"], cwd=str(worktree), capture_output=True, text=True).stdout
    status = subprocess.run(["git", "ls-files", "--others", "--exclude-standard"], cwd=str(worktree), capture_output=True, text=True).stdout
    h = hashlib.sha256(diff.encode("utf-8"))
    for rel in sorted(status.splitlines()):
        p = worktree / rel
        if p.is_file() and not p.is_symlink():
            h.update(rel.encode("utf-8") + b"\0" + p.read_bytes() + b"\0")
    return h.hexdigest()[:16]


def _safe_copy_worktree_files(src_root: Path, dst_root: Path, files: list[str]) -> None:
    for rel in files:
        src = src_root / rel
        dst = dst_root / rel
        if src.is_symlink():
            raise ValueError(f"Refusing to copy symlink from candidate: {rel}")
        if src.exists():
            dst.parent.mkdir(parents=True, exist_ok=True)
            shutil.copy2(src, dst)
        elif dst.exists():
            dst.unlink()


class ExperimentManager:
    def __init__(self, root: str | Path = ".hlrun"):
        self.root = Path(root).resolve()
        self.root.mkdir(parents=True, exist_ok=True)

    @property
    def experiments_root(self) -> Path:
        p = self.root / "experiments"
        p.mkdir(parents=True, exist_ok=True)
        return p

    def default_template(self, env_name: str = "breakout") -> Path:
        return SRC_ROOT / "hlrun" / "templates" / ("ant_policy" if env_name == "ant" else "default_policy")

    def resolve_experiment(self, ref: str | None = "latest") -> Path:
        ref = ref or "latest"
        direct = Path(ref).expanduser()
        if direct.is_dir() and (direct / "ledger.sqlite").exists():
            return direct.resolve()
        if ref == "latest":
            pointer = self.root / "latest"
            if pointer.exists():
                target = self.experiments_root / pointer.read_text(encoding="utf-8").strip()
                if (target / "ledger.sqlite").exists():
                    return target.resolve()
            dirs = sorted(
                (d for d in self.experiments_root.iterdir() if (d / "ledger.sqlite").exists()),
                key=lambda d: d.stat().st_mtime,
                reverse=True,
            )
            if dirs:
                return dirs[0].resolve()
            raise FileNotFoundError(f"No experiments found under {self.experiments_root}")
        exp_dir = (self.experiments_root / ref).resolve()
        if (exp_dir / "ledger.sqlite").exists():
            return exp_dir
        matches = [d for d in self.experiments_root.iterdir() if d.name.startswith(ref) and (d / "ledger.sqlite").exists()]
        if len(matches) == 1:
            return matches[0].resolve()
        raise FileNotFoundError(f"Experiment {ref!r} not found under {self.experiments_root}")

    def _load_manifest(self, exp_dir: Path) -> dict[str, Any]:
        return json.loads((exp_dir / "manifest.json").read_text(encoding="utf-8"))

    def _write_manifest(self, exp_dir: Path, manifest: dict[str, Any]) -> None:
        tmp = exp_dir / "manifest.json.tmp"
        tmp.write_text(json.dumps(manifest, ensure_ascii=False, indent=2), encoding="utf-8")
        tmp.replace(exp_dir / "manifest.json")

    def _sandbox_config(self, manifest: dict[str, Any], override: SandboxConfig | None = None) -> SandboxConfig:
        if override is not None:
            return override
        return SandboxConfig(**manifest.get("sandbox", {}))

    def create(
        self,
        env_name: str = "breakout",
        policy_dir: str | Path | None = None,
        seeds: list[int] | None = None,
        holdout_seeds: list[int] | None = None,
        audit_seeds: list[int] | None = None,
        sandbox_config: SandboxConfig | None = None,
        max_steps: int | None = None,
        min_mean_delta: float | None = None,
        std_penalty: float = 0.0,
        max_worst_regression: float | None = None,
        max_holdout_regression: float | None = None,
        check_holdout: bool = True,
        max_env_steps: int = 10_000_000,
        max_api_cost_usd: float | None = None,
        stall_abort_after: int = 4,
        max_workers: int = 4,
        experiment_id: str | None = None,
        progress_callback=None,
        cancel_event=None,
        constraints: dict[str, Any] | None = None,
        name: str | None = None,
        task_spec: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        if env_name == "mujoco_ant":
            env_name = "ant"
        if task_spec and task_spec.get("env") and env_name == "breakout":
            env_name = str(task_spec["env"])
        is_gym_env = env_name.startswith("gym:")
        is_custom_env = (":" in env_name) and not is_gym_env
        if env_name not in ("breakout", "ant", "dispatch") and not is_custom_env and not is_gym_env:
            raise ValueError(
                f"Unknown environment {env_name!r}. Use 'breakout'/'ant'/'dispatch', 'gym:<EnvId>' (Gymnasium), "
                f"or '/abs/env.py:EnvClass'."
            )
        if is_gym_env and not env_name[4:]:
            raise ValueError("gym: spec must be like gym:CartPole-v1")
        spec = normalize_task_spec(task_spec, env_name, constraints if constraints is not None else (task_spec or {}).get("constraints"))
        eff_constraints = constraints if constraints is not None else (spec.get("constraints") or {})
        env_opts = dict(spec.get("env_params") or {})
        if spec.get("success_min_return") is not None:
            env_opts.setdefault("success_min_return", float(spec["success_min_return"]))
        spec["env_params"] = env_opts

        repo_root = Path(__file__).resolve().parents[2]
        sandbox = sandbox_config or SandboxConfig()
        custom_py = str(sandbox.python_executable or spec.get("python_executable") or "")
        if is_custom_env and not custom_py:
            from .envs import load_custom_env_class
            load_custom_env_class(env_name)  # early validation when main interpreter can import it

        env_max_steps = max_steps if max_steps is not None else (
            env_opts.get("max_steps") or (3600 if env_name == "breakout" else (500 if is_gym_env else 400))
        )
        pinned_max_steps = int(env_max_steps)
        raw_ts = task_spec or {}
        has_spec_min_delta = "min_mean_delta" in raw_ts
        if min_mean_delta is None and has_spec_min_delta:
            min_mean_delta = raw_ts["min_mean_delta"]
        elif min_mean_delta is None and (task_spec is None or spec.get("min_improvement_pct") is None):
            min_mean_delta = 500.0 if env_name == "dispatch" else (5.0 if env_name == "ant" else (2.0 if not is_gym_env else None))
        if "max_worst_regression" in raw_ts and max_worst_regression is None:
            max_worst_regression = raw_ts["max_worst_regression"]
        elif max_worst_regression is None and task_spec is None:
            max_worst_regression = -2000.0 if env_name == "dispatch" else 0.0
        if "max_holdout_regression" in raw_ts and max_holdout_regression is None:
            max_holdout_regression = raw_ts["max_holdout_regression"]
        elif max_holdout_regression is None and task_spec is None:
            max_holdout_regression = 8000.0 if env_name == "dispatch" else (80.0 if env_name == "ant" else 25.0)

        if env_name == "ant" and sandbox.backend == "local":
            found_py = resolve_python_executable_for_env(env_name, repo_root, custom_py)
            if not found_py:
                raise ValueError(
                    "MuJoCo Ant requires a Python interpreter with mujoco+numpy installed. Run: "
                    "uv venv --python 3.12 .venv-3d && uv pip install --python .venv-3d/bin/python mujoco numpy"
                )
            sandbox.python_executable = found_py
        elif is_gym_env and sandbox.backend == "local":
            found_py = resolve_python_executable_for_env(env_name, repo_root, custom_py)
            if found_py:
                sandbox.python_executable = found_py
            import sys as _sys
            py_bin = sandbox.python_executable or _sys.executable
            probe_imp = subprocess.run([py_bin, "-c", "import gymnasium"], capture_output=True, timeout=20)
            if probe_imp.returncode != 0:
                raise ValueError(
                    f"Gymnasium interpreter {py_bin} cannot import gymnasium. Install with: "
                    "uv venv --python 3.12 .venv-gym && uv pip install --python .venv-gym/bin/python gymnasium "
                    "(or set sandbox python_executable / task_spec.python_executable)"
                )

        seeds = seeds or list(DEFAULT_DEV_SEEDS)
        holdout_seeds = holdout_seeds if holdout_seeds is not None else list(DEFAULT_HOLDOUT_SEEDS)
        audit_seeds = audit_seeds if audit_seeds is not None else list(DEFAULT_AUDIT_SEEDS)
        overlap = (set(seeds) & set(holdout_seeds)) or (set(seeds) & set(audit_seeds)) or (set(holdout_seeds) & set(audit_seeds))
        if overlap:
            raise ValueError(f"dev, holdout and audit seeds must be disjoint; overlap: {sorted(overlap)}")

        exp_id = experiment_id or name or datetime.now().strftime("%Y%m%d-%H%M%S") + f"-{re.sub(r'[^A-Za-z0-9_-]', '', env_name)[-12:]}"
        exp_id = re.sub(r"[^A-Za-z0-9_.-]", "-", exp_id)
        exp_dir = self.experiments_root / exp_id
        if exp_dir.exists():
            raise FileExistsError(f"Experiment directory already exists: {exp_dir}")
        (exp_dir / "runs").mkdir(parents=True)

        if policy_dir:
            template = Path(policy_dir)
        else:
            template = template_dir_for_spec(spec)
        repo = PolicyRepo.init_from_template(exp_dir / "policy", template)
        repo.tag("v1")

        manifest = {
            "experiment_id": exp_id,
            "environment": env_name,
            "constraints": eff_constraints or {},
            "task_spec": spec,
            "created_at": datetime.now().isoformat(timespec="seconds"),
            "seeds": list(seeds),
            "holdout_seeds": list(holdout_seeds),
            "audit_seeds": list(audit_seeds),
            "max_steps": pinned_max_steps,
            "platform_fingerprint": platform_fingerprint(),
            "sandbox": sandbox.to_dict(),
            "thresholds": {
                "min_mean_delta": min_mean_delta,
                "fitness_metric": spec["fitness_metric"],
                "direction": spec["direction"],
                "min_improvement_pct": spec.get("min_improvement_pct"),
                "complexity_penalty": spec.get("complexity_penalty", 0.0),
                "std_penalty": std_penalty,
                "max_worst_regression": max_worst_regression,
                "max_holdout_regression": max_holdout_regression,
                "check_holdout": check_holdout,
                "refactor_tolerance": 1.0,
            },
            "budgets": {
                "max_env_steps": max_env_steps,
                "max_api_cost_usd": max_api_cost_usd,
                "stall_abort_after": stall_abort_after,
            },
            "max_workers": max_workers,
            "policy_repo": "policy",
        }
        self._write_manifest(exp_dir, manifest)
        thresholds = manifest["thresholds"]
        ledger = Ledger(exp_dir)
        for key in ("environment", "seeds", "holdout_seeds", "audit_seeds", "max_steps", "platform_fingerprint", "thresholds"):
            ledger.set_meta(key, manifest[key])

        (self.root / "latest").write_text(exp_id, encoding="utf-8")
        repo._git("branch", "-f", "champion", "HEAD")

        baseline_run_id = ledger.next_run_id()
        baseline_run_dir = exp_dir / "runs" / baseline_run_id
        snapshot = repo.export_snapshot(baseline_run_dir / "policy_snapshot", ref="v1")
        baseline_exp = evaluate_policy(
            snapshot,
            seeds,
            baseline_run_dir,
            run_id=baseline_run_id,
            commit=repo.resolve_commit("v1"),
            env_name=env_name,
            split="dev",
            sandbox_config=sandbox,
            max_workers=max_workers,
            progress_callback=progress_callback,
            cancel_event=cancel_event,
            constraints=eff_constraints or None,
            env_options=env_opts or None,
            fitness_spec=thresholds,
        )
        complexity = analyze_policy(snapshot)
        baseline_row = self._row_from_eval(
            baseline_exp,
            run_id=baseline_run_id,
            run_dir=baseline_run_dir,
            parent_run_id=None,
            policy_version="v1",
            change_type="baseline",
            complexity=complexity,
            diff_identifier=complexity["source_hash"],
            thresholds=thresholds,
        )
        ledger.record_run(baseline_row, decision={"accepted": True, "version_tag": "v1", "commit": baseline_exp["commit"], "reason": "initial baseline"})
        ledger.set_meta("best_run_id", baseline_run_id)
        ledger.set_meta("champion_version", "v1")

        if check_holdout and holdout_seeds:
            self._evaluate_sealed_holdout(ledger, exp_dir, manifest, baseline_run_id, "v1", snapshot, sandbox)

        return {
            "experiment_id": exp_id,
            "experiment_dir": str(exp_dir),
            "baseline_run_id": baseline_run_id,
            "baseline": {k: baseline_exp.get(k) for k in ("score_mean", "score_std", "score_worst", "success_rate", "timeout_rate", "failure_reasons", "tests_passed", "kpis", "fitness")},
            "task_spec": spec,
            "seeds": seeds,
            "holdout_seeds_configured": len(holdout_seeds),
            "sandbox_backend": sandbox.backend,
        }

    def _evaluate_sealed_holdout(
        self,
        ledger: Ledger,
        exp_dir: Path,
        manifest: dict[str, Any],
        run_id: str,
        git_ref: str,
        snapshot: Path,
        sandbox: SandboxConfig,
        split: str = "holdout",
    ) -> dict[str, Any]:
        sealed_root = Path(exp_dir) / "sealed_holdout"
        sealed_root.mkdir(parents=True, exist_ok=True)
        os.chmod(sealed_root, 0o700)
        holdout_dir = sealed_root / run_id
        seeds = manifest["holdout_seeds"] if split == "holdout" else manifest["audit_seeds"]
        result = evaluate_policy(
            snapshot,
            seeds,
            holdout_dir,
            run_id=f"{run_id}-{split}",
            commit=git_ref,
            env_name=manifest["environment"],
            split=split,
            sandbox_config=sandbox,
            max_workers=manifest.get("max_workers", 4),
            constraints=manifest.get("constraints") or None,
            env_options=(manifest.get("task_spec") or {}).get("env_params") or None,
            fitness_spec=manifest.get("thresholds"),
        )
        result["_experiment_path"] = str(holdout_dir / "experiment.json")
        ledger.record_holdout(run_id, split, result)
        os.chmod(holdout_dir / "experiment.json", 0o600)
        # Also save lightweight metrics inside run summary only via ledger sealed table.
        return result

    @staticmethod
    def _row_from_eval(
        result: dict[str, Any],
        run_id: str,
        run_dir: Path,
        parent_run_id: str | None,
        policy_version: str,
        change_type: str,
        complexity: dict[str, Any] | None,
        diff_identifier: str | None,
        proposal: dict[str, Any] | None = None,
        rejection_reason: str | None = None,
        status: str = "evaluated",
        cost_usd: float = 0.0,
        thresholds: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        fitness_val = result.get("fitness")
        if fitness_val is None and thresholds is not None and result.get("score_mean") is not None:
            fitness_val = compute_fitness(result, thresholds)
        return {
            "fitness": fitness_val,
            "run_id": run_id,
            "parent_run_id": parent_run_id,
            "policy_version": policy_version,
            "commit": result.get("commit", "uncommitted"),
            "diff_identifier": diff_identifier,
            "change_type": change_type,
            "status": status,
            "accepted": False,
            "split": result.get("split", "dev"),
            "seeds": result.get("seeds", []),
            "score_mean": result.get("score_mean"),
            "score_std": result.get("score_std"),
            "score_worst": result.get("score_worst"),
            "score_best": result.get("score_best"),
            "success_rate": result.get("success_rate"),
            "timeout_rate": result.get("timeout_rate"),
            "illegal_actions": result.get("illegal_actions"),
            "failure_reasons": result.get("failure_reasons", {}),
            "environment_steps": sum(int(ep.get("steps", 0)) for ep in result.get("episodes", [])),
            "duration_sec": result.get("duration_sec"),
            "tests_passed": result.get("tests_passed"),
            "complexity_score": (complexity or {}).get("complexity_score"),
            "loc": (complexity or {}).get("loc"),
            "diagnosis": (proposal or {}).get("diagnosis", ""),
            "hypothesis": (proposal or {}).get("hypothesis", ""),
            "change_summary": (proposal or {}).get("expected_metric", ""),
            "rejection_reason": rejection_reason,
            "run_dir": str(run_dir),
            "experiment_json": str(run_dir / "experiment.json"),
            "proposal": proposal or {},
            "cost_usd": cost_usd,
            "kpis": result.get("kpis", {}),
            "constraint_violations": result.get("constraint_violations", []),
        }

    def run_evaluation(
        self,
        exp_ref: str = "latest",
        ref: str = "latest",
        split: str = "dev",
        sandbox_config: SandboxConfig | None = None,
        progress_callback=None,
        cancel_event=None,
    ) -> dict[str, Any]:
        exp_dir = self.resolve_experiment(exp_ref)
        manifest = self._load_manifest(exp_dir)
        ledger = Ledger(exp_dir)
        repo = PolicyRepo(exp_dir / manifest["policy_repo"])
        sandbox = self._sandbox_config(manifest, sandbox_config)
        run_id = ledger.next_run_id()
        run_dir = exp_dir / "runs" / run_id
        snapshot_dir = run_dir / "policy_snapshot"

        if ref in ("latest", "best", "current"):
            git_ref = "champion"
        else:
            matched = ledger.resolve_run(ref)
            git_ref = matched["git_commit"] if matched and matched.get("git_commit") else ref
        commit = repo.resolve_commit(git_ref)
        repo.export_snapshot(snapshot_dir, ref=commit)
        complexity = analyze_policy(snapshot_dir)

        if split in ("holdout", "audit"):
            result = evaluate_policy(
                snapshot_dir, manifest["holdout_seeds"] if split == "holdout" else manifest["audit_seeds"],
                exp_dir / "sealed_holdout" / run_id, run_id=f"{run_id}-{split}", commit=commit,
                env_name=manifest["environment"], split=split, sandbox_config=sandbox,
                max_workers=manifest.get("max_workers", 4),
                progress_callback=progress_callback, cancel_event=cancel_event,
            )
            result["_experiment_path"] = str(exp_dir / "sealed_holdout" / run_id / "experiment.json")
            ledger.record_holdout(run_id, split, result)
            return result

        eval_seeds = manifest["seeds"] if split == "dev" else manifest["seeds"][:3]
        result = evaluate_policy(
            snapshot_dir, eval_seeds, run_dir, run_id=run_id, commit=commit,
            env_name=manifest["environment"], split=split, sandbox_config=sandbox,
            max_workers=manifest.get("max_workers", 4),
            progress_callback=progress_callback, cancel_event=cancel_event,
        )
        row = self._row_from_eval(
            result, run_id, run_dir, None, self._tag_for_commit(repo, commit),
            "operator_eval", complexity, complexity["source_hash"],
        )
        row["rejection_reason"] = None  # informational evaluation, not a failed candidate
        ledger.record_run(row)
        return result

    @staticmethod
    def _tag_for_commit(repo: PolicyRepo, commit: str) -> str:
        tags = repo._git("tag", "--points-at", commit, check=False).splitlines()
        vtags = sorted((t for t in tags if re.fullmatch(r"v\d+", t)), key=lambda t: int(t[1:]))
        return vtags[-1] if vtags else commit[:8]

    def _select_parent(self, ledger: Ledger, meta_default_best: str, strategy: str, seed: int, thresholds: dict[str, Any] | None = None) -> dict[str, Any]:
        if strategy == "best":
            row = ledger.get_run(ledger.get_meta("best_run_id", meta_default_best))
            if row:
                return row
        accepted = [r for r in ledger.list_runs(1000) if r["accepted"] and r["split"] == "dev" and r.get("score_mean") is not None]
        if not accepted:
            raise RuntimeError("No accepted parent versions available to branch from")
        rng = random.Random(seed)
        if strategy == "random":
            return rng.choice(accepted)
        if strategy == "tournament":
            sample = rng.sample(accepted, min(4, len(accepted)))
            return max(sample, key=lambda r: self._objective_from_row(r, thresholds or {}))
        if strategy == "score_child_prop":
            from contextlib import closing
            with closing(ledger._connect()) as conn:
                children = dict(conn.execute("SELECT parent_run_id, COUNT(*) FROM lineage GROUP BY parent_run_id").fetchall())
            objs = {r["run_id"]: self._objective_from_row(r, thresholds or {}) for r in accepted}
            best_score = max(objs.values())
            weights = []
            for r in accepted:
                scale = max(20.0, abs(best_score) * 0.2)
                diff = (objs[r["run_id"]] - best_score) / scale
                w = math.exp(max(-20.0, min(0.0, 3.0 * diff))) / (1.0 + int(children.get(r["run_id"], 0)))
                weights.append(max(1e-6, w))
            return rng.choices(accepted, weights=weights, k=1)[0]
        row = ledger.get_run(meta_default_best)
        if not row:
            raise RuntimeError("Best run missing from ledger")
        return row

    def _client_for_branch(self, client: AgentClient, artifact_dir: Path) -> AgentClient:
        if isinstance(client, CommandAgentClient):
            return CommandAgentClient(client.command, timeout_sec=client.timeout_sec, artifact_dir=artifact_dir)
        return client

    def improve(
        self,
        exp_ref: str = "latest",
        agent_client: AgentClient | None = None,
        max_iterations: int = 5,
        branches: int = 1,
        parent_strategy: str = "best",
        sandbox_config: SandboxConfig | None = None,
        smoke_seeds_count: int = 0,
        progress_callback=None,
        cancel_event=None,
        constraints: dict[str, Any] | None = None,
    ) -> dict[str, Any]:
        def emit(payload: dict[str, Any]) -> None:
            if progress_callback is not None:
                try:
                    progress_callback(payload)
                except Exception:
                    pass

        def cancelled() -> bool:
            return cancel_event is not None and cancel_event.is_set()

        exp_dir = self.resolve_experiment(exp_ref)
        manifest = self._load_manifest(exp_dir)
        if constraints is not None:
            manifest["constraints"] = constraints
            self._write_manifest(exp_dir, manifest)
        thresholds = manifest["thresholds"]
        budgets = manifest["budgets"]
        ledger = Ledger(exp_dir)
        repo = PolicyRepo(exp_dir / manifest["policy_repo"])
        sandbox_config = self._sandbox_config(manifest, sandbox_config)
        client = agent_client or DemoAgent()

        baseline_row = next((r for r in ledger.list_runs(2000) if r["change_type"] == "baseline"), None)
        if baseline_row is None:
            raise RuntimeError("Experiment ledger has no baseline run")
        baseline_exp = json.loads(Path(baseline_row["experiment_json"]).read_text(encoding="utf-8"))

        stop_reason = "completed"
        history = []
        stall_count = 0

        for iteration in range(1, max_iterations + 1):
            if cancelled():
                stop_reason = "cancelled"
                break
            spent_steps = ledger.total_environment_steps()
            spent_cost = ledger.total_api_cost_usd()
            max_steps_budget = budgets.get("max_env_steps")
            max_cost = budgets.get("max_api_cost_usd")
            if max_steps_budget is not None and spent_steps >= max_steps_budget:
                stop_reason = "environment_step_budget_exhausted"
                break
            if max_cost is not None and spent_cost >= max_cost:
                stop_reason = "api_cost_budget_exhausted"
                break

            parent = self._select_parent(ledger, ledger.get_meta("best_run_id", ""), parent_strategy, seed=iteration + spent_steps, thresholds=thresholds)
            parent_commit = repo.resolve_commit(parent["git_commit"])
            parent_exp = json.loads(Path(parent["experiment_json"]).read_text(encoding="utf-8"))
            emit({
                "type": "iteration_start", "iteration": iteration, "max_iterations": max_iterations,
                "parent_version": parent["policy_version"], "parent_run_id": parent["run_id"], "branches": branches,
            })

            iter_dir = exp_dir / "iterations" / f"iter_{iteration:03d}_{parent['run_id']}_{datetime.now().strftime('%H%M%S%f')[:12]}"
            iter_dir.mkdir(parents=True, exist_ok=True)

            # Prepare clean detached HEAD at parent commit for branch worktrees.
            repo.checkout_ref(parent_commit)
            budget_info = {
                "cumulative_env_steps_used": spent_steps,
                "max_env_steps": max_steps_budget,
                "remaining_env_steps": (max_steps_budget - spent_steps) if max_steps_budget is not None else None,
                "api_cost_usd_spent": round(spent_cost, 4),
                "max_api_cost_usd": max_cost,
                "note": "All probe/eval/holdout environment steps count toward cumulative_env_steps_used.",
            }
            evidence_template = build_evidence(
                ledger=ledger, repo=repo, parent_run=parent, baseline_run=baseline_row,
                run_dir=iter_dir, budget=budget_info,
            )
            write_evidence(evidence_template, iter_dir)
            (iter_dir / "parent_metrics.json").write_text(
                json.dumps({"parent_run_id": parent["run_id"], "parent_version": parent["policy_version"], "dev": parent_exp.get("score_mean")}, indent=2),
                encoding="utf-8",
            )

            run_ids = [ledger.next_run_id() for _ in range(branches)]
            worktrees: list[Path] = []
            branches_state: list[dict[str, Any]] = []
            try:
                for b in range(branches):
                    wt = iter_dir / f"worktree_b{b}"
                    subprocess.run(["git", "worktree", "add", "--detach", "--quiet", str(wt), parent_commit], cwd=str(repo.path), check=True)
                    worktrees.append(wt)
                    branches_state.append(
                        {
                            "branch_index": b, "run_id": run_ids[b], "worktree": wt, "repo": PolicyRepo(wt),
                            "run_dir": exp_dir / "runs" / run_ids[b],
                            "proposal_obj": None, "proposal": None, "preflight_ok": False,
                            "preflight_reason": "", "changed_files": [], "agent_error": None,
                            "tests_passed": False, "eval": None, "complexity": None,
                            "dev_admitted": False, "gate_reasons": [], "objective": -1e18, "cost_usd": 0.0,
                        }
                    )

                # 1) Concurrent agent proposals inside isolated git worktrees.
                def propose_one(st: dict[str, Any]) -> None:
                    b = st["branch_index"]
                    art = iter_dir / f"agent_branch_{b}"
                    local_client = self._client_for_branch(client, art)
                    try:
                        local_client.cancel_event = cancel_event
                    except Exception:
                        pass
                    emit({"type": "branch_proposing", "iteration": iteration, "branch_index": b, "branches": branches})
                    try:
                        ev = dict(evidence_template)
                        ev["branch_index"] = b
                        ev["total_branches"] = branches
                        proposal_obj = local_client.propose(ev, st["worktree"], branch_index=b)
                        st["proposal_obj"] = proposal_obj
                        st["proposal"] = proposal_obj.to_dict()
                        st["cost_usd"] = float(proposal_obj.cost_usd)
                        emit({
                            "type": "branch_proposed", "iteration": iteration, "branch_index": b,
                            "signature": proposal_obj.signature, "change_type": proposal_obj.change_type,
                            "hypothesis": proposal_obj.hypothesis[:300], "diagnosis": proposal_obj.diagnosis[:300],
                            "changed_files": proposal_obj.changed_files,
                        })
                    except NoMoreProposals:
                        st["no_more_proposals"] = True
                        st["proposal"] = {"diagnosis": "agent signaled convergence", "hypothesis": ""}
                        emit({"type": "branch_converged", "branch_index": b})
                    except AgentCancelled:
                        st["cancelled"] = True
                        st["proposal"] = {"diagnosis": "cancelled by operator", "hypothesis": ""}
                    except Exception as exc:
                        st["agent_error"] = f"{type(exc).__name__}: {exc}"
                        st["proposal"] = {"diagnosis": "agent call failed", "hypothesis": "", "feedback": st["agent_error"]}
                        emit({"type": "branch_agent_error", "branch_index": b, "error": st["agent_error"]})

                with ThreadPoolExecutor(max_workers=max(1, min(branches, 4))) as pool:
                    list(pool.map(propose_one, branches_state))
                if cancelled() or all(st.get("cancelled") for st in branches_state):
                    stop_reason = "cancelled"
                    break
                if all(st.get("no_more_proposals") for st in branches_state):
                    stop_reason = "agent_converged_no_more_proposals"
                    break

                # 2) Preflight diff review on every branch (fail fast, zero episode runs).
                for st in branches_state:
                    st["run_dir"].mkdir(parents=True, exist_ok=True)
                    (st["run_dir"] / "proposal.json").write_text(json.dumps(st["proposal"], ensure_ascii=False, indent=2), encoding="utf-8")
                    if st["agent_error"]:
                        st["preflight_reason"] = f"agent_error: {st['agent_error']}"
                        continue
                    declared = st["proposal"].get("changed_files") or []
                    # If agent omitted changed_files, trust reviewed git status instead of failing clerical omission.
                    ok, reason, changed = st["repo"].preflight_changes(declared if declared else None)
                    st["preflight_ok"] = ok
                    st["preflight_reason"] = reason
                    st["changed_files"] = changed
                    if ok:
                        st["diff_id"] = _diff_identifier(st["worktree"], st["repo"])
                    else:
                        (st["run_dir"] / "proposal.json").write_text(
                            json.dumps({**st["proposal"], "feedback": reason}, ensure_ascii=False, indent=2), encoding="utf-8"
                        )
                        st["proposal"]["feedback"] = reason
                    emit({
                        "type": "preflight", "branch_index": st["branch_index"], "run_id": st["run_id"],
                        "ok": ok, "reason": reason, "changed_files": st["changed_files"],
                    })
                if cancelled():
                    stop_reason = "cancelled"
                    break

                # 2b) Handle diagnostic probes and pure-memory maintenance separately from policy gates.
                special_states = [
                    st for st in branches_state
                    if st["preflight_ok"] and (
                        st["proposal"]["change_type"] == "probe" or st["changed_files"] == ["memory.md"]
                    )
                ]
                for st in special_states:
                    self._run_special_branch(ledger, repo, st, parent, manifest, sandbox_config)
                    st["recorded_separately"] = True

                # 3) Test gate (unit + immutable platform contract/source audit) concurrently.
                test_passed_states = []

                def test_one(st: dict[str, Any]) -> None:
                    snap_dir = st["run_dir"] / "policy_snapshot"
                    st["repo"].export_snapshot(snap_dir, ref=None)
                    st["complexity"] = analyze_policy(snap_dir)
                    emit({"type": "branch_tests_start", "branch_index": st["branch_index"], "run_id": st["run_id"]})
                    passed, feedback = run_tests_gate(SandboxExecutor(sandbox_config, cancel_event=cancel_event), snap_dir, st["run_dir"] / "tests", env_name=manifest["environment"])
                    st["tests_passed"] = passed
                    st["tests_feedback"] = feedback
                    emit({"type": "branch_tests_done", "branch_index": st["branch_index"], "run_id": st["run_id"], "passed": passed})

                with ThreadPoolExecutor(max_workers=max(1, min(branches, max_workers_global(manifest)))) as pool:
                    tasks = [st for st in branches_state if st["preflight_ok"] and not st.get("recorded_separately")]
                    list(pool.map(test_one, tasks))
                if cancelled():
                    stop_reason = "cancelled"
                    break
                test_passed_states = [st for st in branches_state if st["preflight_ok"] and st["tests_passed"] and not st.get("recorded_separately")]

                # Optional smoke stage for catastrophic candidates before full dev evaluation.
                if smoke_seeds_count > 0 and test_passed_states and len(manifest["seeds"]) > smoke_seeds_count:
                    smoke_seeds = manifest["seeds"][: smoke_seeds_count]
                    smoke_map: dict[str, dict[str, Any]] = {}

                    def smoke_one(st: dict[str, Any]) -> tuple[str, dict[str, Any]]:
                        r = evaluate_policy(
                            st["run_dir"] / "policy_snapshot", smoke_seeds, st["run_dir"] / "smoke",
                            run_id=f"{st['run_id']}-smoke", commit="candidate", env_name=manifest["environment"],
                            split="smoke", sandbox_config=sandbox_config, max_workers=1,
                            progress_callback=lambda ev: emit({**ev, "branch_index": st["branch_index"]}),
                            cancel_event=cancel_event,
                        )
                        return st["run_id"], r

                    with ThreadPoolExecutor(max_workers=max(1, min(len(test_passed_states), manifest.get("max_workers", 4)))) as pool:
                        for rid, res in pool.map(smoke_one, test_passed_states):
                            smoke_map[rid] = res
                    parent_scores_smoke = self._scores_on_seeds(parent_exp, smoke_seeds)
                    ref_smoke_mean = statistics.fmean(parent_scores_smoke) if parent_scores_smoke else 0.0
                    survivors = []
                    for st in test_passed_states:
                        res = smoke_map[st["run_id"]]
                        st["smoke_score_mean"] = res["score_mean"]
                        if st["proposal"]["change_type"] != "refactor" and res["score_mean"] < 0.5 * ref_smoke_mean and ref_smoke_mean > 0:
                            st["preflight_reason"] = f"smoke gate rejected: score_mean {res['score_mean']} < 50% of parent smoke mean {ref_smoke_mean:.1f}"
                        else:
                            survivors.append(st)
                    test_passed_states = survivors

                # 4) Full dev-seed evaluation of surviving branches, bounded total subprocess workers.
                def eval_one(st: dict[str, Any]) -> None:
                    inner_workers = max(1, manifest.get("max_workers", 4) // max(1, len(test_passed_states)))
                    emit({"type": "branch_eval_start", "branch_index": st["branch_index"], "run_id": st["run_id"], "seeds": len(manifest["seeds"])})
                    st["eval"] = evaluate_policy(
                        st["run_dir"] / "policy_snapshot", manifest["seeds"], st["run_dir"],
                        run_id=st["run_id"], commit="uncommitted",
                        env_name=manifest["environment"], split="dev", sandbox_config=sandbox_config,
                        max_workers=inner_workers, baseline=baseline_exp, previous_run_id=parent["run_id"],
                        progress_callback=lambda ev: emit({**ev, "branch_index": st["branch_index"], "candidate_run_id": st["run_id"]}),
                        cancel_event=cancel_event, constraints=manifest.get("constraints") or None,
                        env_options=(manifest.get("task_spec") or {}).get("env_params") or None,
                        fitness_spec=thresholds,
                    )
                    if not st["eval"].get("cancelled"):
                        self._score_dev_gate(st, parent, thresholds)

                with ThreadPoolExecutor(max_workers=max(1, min(len(test_passed_states), 4))) as pool:
                    list(pool.map(eval_one, test_passed_states))
                if cancelled():
                    for st in branches_state:
                        self._record_branch(ledger, st, parent["run_id"], accepted=False, version_tag=None, commit=None, rejection_reason=None, cancelled=True, thresholds=thresholds)
                    history.append({
                        "iteration": iteration, "parent_run_id": parent["run_id"],
                        "parent_version": parent["policy_version"], "reason": "cancelled", "branches": [],
                    })
                    stop_reason = "cancelled"
                    emit({"type": "cancelled", "iteration": iteration})
                    break

                evaluated_states = [st for st in test_passed_states if st["eval"] is not None]
                if evaluated_states:
                    stall_count = 0
                    best_dev = max(
                        evaluated_states,
                        key=lambda s: (s["dev_admitted"], round(s["objective"], 6), -float(s["complexity"]["complexity_score"])),
                    )
                else:
                    has_normal_attempt = any(not st.get("recorded_separately") for st in branches_state)
                    if has_normal_attempt:
                        stall_count += 1
                    best_dev = None

                winner = None
                if evaluated_states and best_dev is not None:
                    rejection_summary = "; ".join(best_dev["gate_reasons"]) or "all evaluated branches failed admission or sealed holdout gates"
                else:
                    rejection_summary = (
                        "probe/memory maintenance round completed"
                        if special_states and not any(not st.get("recorded_separately") for st in branches_state)
                        else "No branch reached dev evaluation (preflight/test/smoke rejected or agent failed)"
                    )
                if best_dev is not None and best_dev["dev_admitted"]:
                    cand_holdout = None
                    parent_holdout = ledger.get_holdout(parent["run_id"])
                    if thresholds.get("check_holdout", True) and manifest.get("holdout_seeds"):
                        cand_holdout = self._evaluate_sealed_holdout(
                            ledger, exp_dir, manifest, best_dev["run_id"], "candidate", best_dev["run_dir"] / "policy_snapshot", sandbox_config
                        )
                    holdout_ok, holdout_reason = True, "holdout gate passed (or disabled)"
                    if cand_holdout is not None and parent_holdout is not None and thresholds.get("max_holdout_regression") is not None:
                        parent_h_data = {}
                        p_hp = parent_holdout.get("experiment_json") or ""
                        if p_hp and Path(p_hp).exists():
                            try:
                                parent_h_data = json.loads(Path(p_hp).read_text(encoding="utf-8"))
                            except Exception:
                                parent_h_data = {}
                        cand_fit_h = cand_holdout.get("fitness")
                        if cand_fit_h is None:
                            cand_fit_h = compute_fitness(cand_holdout, thresholds)
                        if cand_fit_h is None:
                            cand_fit_h = float(cand_holdout["score_mean"])
                        parent_fit_h = parent_h_data.get("fitness") or compute_fitness(parent_h_data, thresholds)
                        if parent_fit_h is None:
                            parent_fit_h = float(parent_holdout["score_mean"])
                        drop = float(cand_fit_h) - float(parent_fit_h)
                        limit = -abs(float(thresholds.get("max_holdout_regression")))
                        holdout_ok = drop >= limit
                        # Hard constraints ALSO apply on sealed holdout domain shift (never disclosed in numbers, only pass/fail)
                        h_viol = cand_holdout.get("constraint_violations") or []
                        if holdout_ok and h_viol:
                            holdout_ok = False
                            holdout_reason = "sealed holdout hard business constraint violated (candidate overfit to dev)"

                    if holdout_ok:
                        winner = best_dev
                    else:
                        best_dev["gate_reasons"].append(holdout_reason)
                        rejection_summary = holdout_reason

                # Persist branch outcomes and decisions (holdout numbers never enter decision.json or JSONL).
                for st in branches_state:
                    if st is winner or st.get("recorded_separately"):
                        continue
                    if st["agent_error"]:
                        reason = st["preflight_reason"]
                    elif not st["preflight_ok"]:
                        reason = "rejected_preflight: " + st["preflight_reason"]
                    elif not st["tests_passed"]:
                        reason = "rejected_tests: unit or contract tests failed"
                    elif st["eval"] is None:
                        reason = st.get("preflight_reason") or "rejected_smoke_gate"
                    else:
                        reason = "rejected_gate: " + ("; ".join(st["gate_reasons"]) if st["gate_reasons"] else "outcompeted_by_better_branch")
                    st["final_rejection"] = reason
                    self._record_branch(ledger, st, parent["run_id"], accepted=False, version_tag=None, commit=None, rejection_reason=reason, thresholds=thresholds)

                new_commit = None
                new_tag = None
                if winner is not None:
                    repo.checkout_ref(parent_commit)
                    _safe_copy_worktree_files(winner["run_dir"] / "policy_snapshot", repo.path, winner["changed_files"])
                    ok, reason, _ = repo.preflight_changes(winner["changed_files"])
                    if not ok:
                        raise RuntimeError(f"Post-selection preflight failed unexpectedly: {reason}")
                    msg = f"[{winner['proposal']['change_type']}] {winner['proposal']['signature']}: {winner['proposal']['hypothesis'][:90]}"
                    repo._git("add", "-A")
                    repo._git("commit", "-q", "-m", msg)
                    new_commit = repo.head()
                    new_tag = repo.next_version_tag()
                    repo.tag(new_tag, new_commit)
                    self._record_branch(ledger, winner, parent["run_id"], accepted=True, version_tag=new_tag, commit=new_commit, rejection_reason=None, thresholds=thresholds)
                    exp_json_file = Path(winner["run_dir"]) / "experiment.json"
                    exp_json_data = json.loads(exp_json_file.read_text(encoding="utf-8"))
                    exp_json_data["commit"] = new_commit
                    exp_json_data["version_tag"] = new_tag
                    exp_json_data["accepted"] = True
                    exp_json_file.write_text(json.dumps(exp_json_data, ensure_ascii=False, indent=2), encoding="utf-8")

                    # Update global champion pointer only if this candidate beats (or matches-refactor) global best.
                    global_best = ledger.get_run(ledger.get_meta("best_run_id"))
                    win_obj = winner["objective"]
                    best_obj = self._objective_from_row(global_best, thresholds) if global_best else -1e18
                    is_champion_upgrade = win_obj >= best_obj - 1e-6
                    if is_champion_upgrade or winner["proposal"]["change_type"] == "refactor":
                        if is_champion_upgrade:
                            repo._git("branch", "-f", "champion", new_commit)
                            ledger.set_meta("best_run_id", winner["run_id"])
                            ledger.set_meta("champion_version", new_tag)
                    repo._git("checkout", "-q", "champion")
                    rejection_summary = "accepted"
                    decision_summary_reason = "accepted"
                else:
                    new_tag = None
                    repo.checkout_ref("champion")
                    decision_summary_reason = rejection_summary

                iter_decision = {
                    "iteration": iteration,
                    "parent_run_id": parent["run_id"],
                    "parent_version": parent["policy_version"],
                    "accepted_run_id": winner["run_id"] if winner else None,
                    "accepted_version": new_tag,
                    "commit": new_commit,
                    "stall_count": stall_count,
                    "branches": [
                        {
                            "branch_index": st["branch_index"],
                            "run_id": st["run_id"],
                            "signature": (st["proposal"] or {}).get("signature"),
                            "change_type": (st["proposal"] or {}).get("change_type"),
                            "tests_passed": st["tests_passed"],
                            "score_mean": st["eval"]["score_mean"] if st["eval"] else None,
                            "score_worst": st["eval"]["score_worst"] if st["eval"] else None,
                            "failure_reasons": st["eval"]["failure_reasons"] if st["eval"] else None,
                            "complexity_score": (st["complexity"] or {}).get("complexity_score"),
                            "accepted": st is winner,
                            "reason": "accepted" if st is winner else st.get("final_rejection", st["preflight_reason"]),
                        }
                        for st in branches_state
                    ],
                    "reason": decision_summary_reason,
                }
                (iter_dir / "decision.json").write_text(json.dumps(iter_decision, ensure_ascii=False, indent=2), encoding="utf-8")
                history.append(iter_decision)
                emit({
                    "type": "gate_decision", "iteration": iteration, "accepted": bool(winner),
                    "version_tag": new_tag, "champion_version": ledger.get_meta("champion_version"),
                    "reason": decision_summary_reason, "branches": iter_decision["branches"],
                    "champion_dev_mean": (ledger.get_run(ledger.get_meta("best_run_id")) or {}).get("score_mean"),
                })

                if stall_count >= int(budgets.get("stall_abort_after", 4)):
                    stop_reason = "stalledSearch: consecutive iterations failed before dev evaluation"
                    break
            finally:
                for wt in worktrees:
                    subprocess.run(["git", "worktree", "remove", "--force", str(wt)], cwd=str(repo.path), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                subprocess.run(["git", "worktree", "prune"], cwd=str(repo.path), stdout=subprocess.DEVNULL, stderr=subprocess.DEVNULL)
                repo._git("checkout", "-q", "champion", check=False)

        repo.checkout_ref("champion")
        emit({
            "type": "improve_finished", "stop_reason": stop_reason,
            "champion_version": ledger.get_meta("champion_version"), "iterations_run": len(history),
        })
        return {
            "experiment_dir": str(exp_dir),
            "stop_reason": stop_reason,
            "champion_version": ledger.get_meta("champion_version"),
            "best_run_id": ledger.get_meta("best_run_id"),
            "iterations_run": len(history),
            "history": history,
            "total_environment_steps": ledger.total_environment_steps(),
            "total_api_cost_usd": round(ledger.total_api_cost_usd(), 4),
        }

    def _scores_on_seeds(self, exp: dict[str, Any], seeds: list[int]) -> list[float]:
        by_seed = {ep["seed"]: ep["score"] for ep in exp.get("episodes", [])}
        return [float(by_seed[s]) for s in seeds if s in by_seed]

    def _objective_from_row(self, row: dict[str, Any] | None, thresholds: dict[str, Any]) -> float:
        if not row or row.get("score_mean") is None:
            return -1e18
        std_pen = float(thresholds.get("std_penalty", 0.0))
        c_pen = float(thresholds.get("complexity_penalty", 0.0) or 0.0)
        base_fit = float(row["fitness"]) if row.get("fitness") is not None else float(row["score_mean"])
        return base_fit - std_pen * float(row.get("score_std") or 0.0) - c_pen * float(row.get("complexity_score") or 0.0)

    def _score_dev_gate(self, st: dict[str, Any], parent: dict[str, Any], thresholds: dict[str, Any]) -> None:
        ev = st["eval"]
        mean = float(ev["score_mean"])
        std = float(ev["score_std"])
        parent_mean = float(parent.get("score_mean") or 0.0)
        parent_worst = float(parent.get("score_worst") or 0.0)
        change_type = st["proposal"]["change_type"]
        reasons: list[str] = []
        for cv in (ev.get("constraint_violations") or []):
            reasons.append(f"hard constraint violated: {cv}")

        if thresholds.get("max_worst_regression") is not None:
            worst_tol = abs(float(thresholds.get("max_worst_regression", 0.0)))
            if float(ev["score_worst"]) < parent_worst - worst_tol:
                reasons.append(f"score_worst regressed ({ev['score_worst']} < {parent_worst} - {worst_tol})")

        fit_c = float(ev["fitness"]) if ev.get("fitness") is not None else mean
        fit_p = float(parent["fitness"]) if parent.get("fitness") is not None else parent_mean
        c_pen = float(thresholds.get("complexity_penalty", 0.0) or 0.0)
        st["objective"] = fit_c - float(thresholds.get("std_penalty", 0.0)) * std - c_pen * float((st.get("complexity") or {}).get("complexity_score") or 0.0)

        if change_type == "refactor":
            tol = float(thresholds.get("refactor_tolerance", 1.0))
            c_now = float(st["complexity"]["complexity_score"])
            c_parent = float(parent.get("complexity_score") or c_now)
            if fit_c < fit_p - tol:
                reasons.append(f"refactor dropped fitness ({fit_c:.4f} < {fit_p:.4f} - {tol})")
            if c_now >= c_parent - 1e-6:
                reasons.append(f"refactor did not reduce complexity_score ({c_now} >= {c_parent})")
        else:
            abs_min = float(thresholds["min_mean_delta"]) if thresholds.get("min_mean_delta") is not None else 0.0
            pct_min = float(thresholds.get("min_improvement_pct") or 0.0)
            req_gain = max(abs_min, abs(fit_p) * pct_min)
            if req_gain <= 0:
                req_gain = 1e-9
            if fit_c < fit_p + req_gain - 1e-12:
                reasons.append(f"mean improvement below threshold (fitness {fit_c:.4f} < {fit_p:.4f} + {req_gain:.4f})")

        if not st["tests_passed"]:
            reasons.append("tests failed")
        st["gate_reasons"] = reasons
        st["dev_admitted"] = not reasons

    def _run_special_branch(self, ledger: Ledger, repo: PolicyRepo, st: dict[str, Any], parent: dict[str, Any], manifest: dict[str, Any], sandbox_config: SandboxConfig) -> None:
        run_dir: Path = st["run_dir"]
        snap_dir = run_dir / "policy_snapshot"
        st["repo"].export_snapshot(snap_dir, ref=None)
        st["complexity"] = analyze_policy(snap_dir)
        change_type = st["proposal"]["change_type"]
        proposal = dict(st["proposal"])

        if change_type == "probe":
            scripts = [f for f in st["changed_files"] if f.startswith("tests/probe") and f.endswith(".py")]
            if not scripts:
                st["recorded_separately"] = True
                ledger.append_event("probe_invalid", {"run_id": st["run_id"], "reason": "no tests/probe*.py changed"})
                row = self._row_from_eval(
                    {"run_id": st["run_id"], "commit": "uncommitted", "split": "dev", "seeds": [], "tests_passed": False},
                    st["run_id"], run_dir, parent["run_id"], parent["policy_version"], "probe",
                    st["complexity"], _diff_identifier(st["worktree"], st["repo"]),
                    proposal=proposal, rejection_reason="probe rejected: no tests/probe*.py script changed", status="rejected",
                    cost_usd=st.get("cost_usd", 0.0),
                )
                ledger.record_run(row)
                return

            executor = SandboxExecutor(sandbox_config)
            findings = []
            total_env_steps = 0
            all_ok = True
            for idx, script in enumerate(scripts[:5]):
                work_sub = run_dir / "probes" / f"p{idx}"
                outcome = executor.run_probe_script(snap_dir, script, work_sub, env_name=manifest["environment"])
                stdout_txt = _read_tail(outcome.stdout_path, 2400)
                stderr_txt = _read_tail(outcome.stderr_path, 800)
                ok = outcome.returncode == 0 and not outcome.timed_out and not outcome.cancelled
                all_ok = all_ok and ok
                steps_spent = 0
                for jf in work_sub.glob("*_result.json"):
                    try:
                        steps_spent += int(json.loads(jf.read_text()).get("env_steps", 0))
                    except Exception:
                        pass
                total_env_steps += steps_spent
                findings.append(f"[{script} ok={ok}]\n{stdout_txt}" + (f"\nstderr: {stderr_txt}" if stderr_txt and not ok else ""))

            merged_findings = _tail("\n\n".join(findings), 6000)
            (run_dir / "probe_findings.json").write_text(json.dumps({"findings": merged_findings, "env_steps": total_env_steps, "ok": all_ok}, ensure_ascii=False, indent=2), encoding="utf-8")
            # Save probe scripts + memory into an immutable git object (tag probe-<run_id>, not a champion tag).
            repo.checkout_ref(parent["git_commit"])
            _safe_copy_worktree_files(snap_dir, repo.path, st["changed_files"])
            repo._git("add", "-A")
            repo._git("commit", "-q", "--allow-empty", "-m", f"[probe] {proposal.get('signature', 'probe')}")
            probe_commit = repo.head()
            repo._git("tag", f"probe-{st['run_id']}", probe_commit)
            repo.checkout_ref("champion")

            history_list = list(ledger.get_meta("probe_history", []))
            mem_after = (snap_dir / "memory.md").read_text(encoding="utf-8") if (snap_dir / "memory.md").exists() else ""
            history_list.append({
                "run_id": st["run_id"], "tag": f"probe-{st['run_id']}", "signature": proposal.get("signature", ""),
                "ok": all_ok, "env_steps": total_env_steps, "findings": merged_findings, "memory_after_probe": mem_after,
            })
            ledger.set_meta("probe_history", history_list[-10:])

            row = self._row_from_eval(
                {"run_id": st["run_id"], "commit": probe_commit, "split": "dev", "seeds": [], "tests_passed": None},
                st["run_id"], run_dir, parent["run_id"], parent["policy_version"], "probe",
                st["complexity"], probe_commit[:12], proposal={**proposal, "feedback": merged_findings[:1500]},
                rejection_reason=None, status="probe_recorded", cost_usd=st.get("cost_usd", 0.0),
            )
            row["environment_steps"] = total_env_steps
            row["score_mean"] = None
            row["score_std"] = None
            row["score_worst"] = None
            row["success_rate"] = None
            ledger.record_run(row)
            return

        # Pure memory.md update: commit onto lineage as an annotated HS bookkeeping commit (keeps metrics identical).
        repo.checkout_ref(parent["git_commit"])
        _safe_copy_worktree_files(snap_dir, repo.path, ["memory.md"])
        repo._git("add", "memory.md")
        repo._git("commit", "-q", "-m", f"[memory] update HS cross-round memory ({st['run_id']})")
        new_commit = repo.head()
        mem_tag = f"memory-{st['run_id']}"
        repo.tag(mem_tag, new_commit)
        repo.checkout_ref("champion")
        parent_exp = json.loads(Path(parent["experiment_json"]).read_text(encoding="utf-8"))
        row = self._row_from_eval(
            {**parent_exp, "commit": new_commit, "run_id": st["run_id"]},
            st["run_id"], run_dir, parent["run_id"], parent["policy_version"], "memory",
            st["complexity"], new_commit[:12], proposal=proposal, rejection_reason=None, status="memory_updated",
            cost_usd=st.get("cost_usd", 0.0),
        )
        ledger.record_run(row, decision={"accepted": True, "version_tag": parent["policy_version"], "commit": new_commit, "reason": f"memory update ({mem_tag})"})

    def _record_branch(
        self, ledger: Ledger, st: dict[str, Any], parent_run_id: str,
        accepted: bool, version_tag: str | None, commit: str | None, rejection_reason: str | None,
        cancelled: bool = False,
        thresholds: dict[str, Any] | None = None,
    ) -> None:
        run_dir = st["run_dir"]
        run_dir.mkdir(parents=True, exist_ok=True)
        eval_result = st["eval"] or {
            "run_id": st["run_id"],
            "commit": commit or "uncommitted",
            "split": "dev",
            "seeds": [],
            "tests_passed": st["tests_passed"],
        }
        proposal = dict(st["proposal"] or {})
        feedback_parts = [str(proposal.get("feedback") or "")]
        if not st.get("tests_passed") and st.get("tests_feedback"):
            feedback_parts.append(st["tests_feedback"][:1500])
        if rejection_reason:
            feedback_parts.insert(0, rejection_reason)
        proposal["feedback"] = _tail(" ".join(p for p in feedback_parts if p), 1800)
        row = self._row_from_eval(
            eval_result,
            run_id=st["run_id"],
            run_dir=run_dir,
            parent_run_id=parent_run_id,
            policy_version=version_tag or f"cand-{st['branch_index']}",
            change_type=proposal.get("change_type", "structural"),
            complexity=st.get("complexity"),
            diff_identifier=st.get("diff_id"),
            proposal=proposal,
            rejection_reason=rejection_reason,
            status="accepted" if accepted else "rejected",
            cost_usd=st.get("cost_usd", 0.0),
            thresholds=thresholds,
        )
        if cancelled:
            row["status"] = "cancelled"
            row["rejection_reason"] = None
            ledger.record_run(row)
            (run_dir / "decision.json").write_text(
                json.dumps({"accepted": False, "cancelled": True, "reason": "cancelled by operator"}, ensure_ascii=False, indent=2),
                encoding="utf-8",
            )
            return
        if not accepted:
            row["status"] = "rejected"
        ledger.record_run(row)
        ledger.record_decision(
            st["run_id"],
            {
                "accepted": accepted,
                "version_tag": version_tag,
                "commit": commit,
                "reason": "accepted" if accepted else (rejection_reason or "rejected"),
            },
        )
        exp_json_path = Path(row["experiment_json"])
        if not exp_json_path.exists():
            minimal = {
                "run_id": st["run_id"], "commit": "uncommitted", "environment": "breakout",
                "seeds": [], "score_mean": None, "score_std": None, "score_worst": None,
                "success_rate": None, "timeout_rate": None, "failure_reasons": {},
                "tests_passed": st["tests_passed"], "rejection_reason": rejection_reason,
                "replays": [], "episodes": [],
            }
            exp_json_path.write_text(json.dumps(minimal, ensure_ascii=False, indent=2), encoding="utf-8")
        (run_dir / "decision.json").write_text(
            json.dumps({"accepted": accepted, "version_tag": version_tag, "commit": commit, "reason": rejection_reason or "accepted"}, ensure_ascii=False, indent=2),
            encoding="utf-8",
        )

    def compare(self, exp_ref: str, ref_a: str, ref_b: str) -> dict[str, Any]:
        exp_dir = self.resolve_experiment(exp_ref)
        ledger = Ledger(exp_dir)
        repo = PolicyRepo(exp_dir / "policy")
        ra = ledger.resolve_run(ref_a)
        rb = ledger.resolve_run(ref_b)
        if not ra or not rb:
            raise KeyError(f"Could not resolve both refs ({ref_a!r}, {ref_b!r}) to evaluated runs")
        ea = json.loads(Path(ra["experiment_json"]).read_text(encoding="utf-8")) if Path(ra["experiment_json"]).exists() else {}
        eb = json.loads(Path(rb["experiment_json"]).read_text(encoding="utf-8")) if Path(rb["experiment_json"]).exists() else {}
        diff_stat = "(no git diff)"
        diff_text = ""
        try:
            ca, cb = repo.resolve_commit(ra["git_commit"]), repo.resolve_commit(rb["git_commit"])
            if ca != cb:
                diff_stat = repo.diff_stat(ca, cb)
                diff_text = repo.diff(ca, cb)
            else:
                diff_stat = "(identical commit tree)"
        except Exception:
            # Uncommitted candidate snapshots archived in run dirs can still be diffed.
            import difflib
            snap_a, snap_b = Path(ra["run_dir"]) / "policy_snapshot", Path(rb["run_dir"]) / "policy_snapshot"
            if snap_a.is_dir() and snap_b.is_dir():
                lines: list[str] = []
                rel_files = sorted({p.relative_to(snap_a).as_posix() for p in snap_a.rglob("*") if p.is_file() and "__pycache__" not in p.parts} | {p.relative_to(snap_b).as_posix() for p in snap_b.rglob("*") if p.is_file() and "__pycache__" not in p.parts})
                for rel in rel_files:
                    ta = (snap_a / rel).read_text(encoding="utf-8", errors="replace").splitlines(keepends=True) if (snap_a / rel).exists() else []
                    tb = (snap_b / rel).read_text(encoding="utf-8", errors="replace").splitlines(keepends=True) if (snap_b / rel).exists() else []
                    lines.extend(difflib.unified_diff(ta, tb, fromfile=f"a/{rel}", tofile=f"b/{rel}"))
                diff_text = "".join(lines)
                diff_stat = f"{len(diff_text.splitlines())} diff lines across {len(rel_files)} files (snapshot diff)"
        return {
            "a": {k: ra.get(k) for k in ("run_id", "policy_version", "git_commit", "score_mean", "score_std", "score_worst", "success_rate", "timeout_rate", "complexity_score", "loc", "failure_reasons")},
            "b": {k: rb.get(k) for k in ("run_id", "policy_version", "git_commit", "score_mean", "score_std", "score_worst", "success_rate", "timeout_rate", "complexity_score", "loc", "failure_reasons")},
            "delta_b_minus_a": compare_metrics(ea or ra, eb or rb),
            "complexity_delta": round(float(rb.get("complexity_score") or 0) - float(ra.get("complexity_score") or 0), 3),
            "diff_stat": diff_stat,
            "diff": diff_text,
            "replays_a": ea.get("replays", []),
            "replays_b": eb.get("replays", []),
        }


def max_workers_global(manifest: dict[str, Any]) -> int:
    return int(manifest.get("max_workers", 4))
