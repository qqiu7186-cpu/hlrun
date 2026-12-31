from __future__ import annotations

import json
import statistics
import threading
import time
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path
from typing import Any

from .replay import export_replay_html
from .sandbox import SandboxConfig, SandboxExecutor
from .task_spec import compute_fitness

PLATFORM_VERSION = "hlrun/0.1.0"


def summarize_episodes(episodes: list[dict[str, Any]]) -> dict[str, Any]:
    scores = [float(ep["score"]) for ep in episodes]
    n = len(scores) or 1
    failures = [ep for ep in episodes if not ep["success"]]
    failure_reasons: dict[str, int] = {}
    for ep in failures:
        reason = ep.get("termination_reason") or "unknown"
        failure_reasons[reason] = failure_reasons.get(reason, 0) + 1
    score_mean = statistics.fmean(scores) if scores else 0.0
    score_std = statistics.stdev(scores) if len(scores) > 1 else 0.0
    return {
        "score_mean": round(score_mean, 3),
        "score_std": round(score_std, 3),
        "score_worst": min(scores) if scores else 0,
        "score_best": max(scores) if scores else 0,
        "score_median": statistics.median(scores) if scores else 0,
        "success_rate": round(sum(1 for ep in episodes if ep["success"]) / n, 4),
        "timeout_rate": round(sum(1 for ep in episodes if ep["termination_reason"] == "timeout") / n, 4),
        "policy_error_rate": round(sum(1 for ep in episodes if ep["termination_reason"] == "policy_error") / n, 4),
        "illegal_actions": sum(int(ep.get("illegal_actions", 0)) for ep in episodes),
        "direction_flips_mean": round(statistics.fmean(ep.get("direction_flips", 0) for ep in episodes), 2) if episodes else 0,
        "bricks_cleared_mean": round(statistics.fmean(ep.get("bricks_cleared", 0) for ep in episodes), 2) if episodes else 0,
        "policy_time_ms_mean": round(statistics.fmean(ep.get("policy_time_ms_mean", 0.0) for ep in episodes), 4) if episodes else 0.0,
        "policy_time_ms_max": round(max((ep.get("policy_time_ms_max", 0.0) for ep in episodes), default=0.0), 4),
        "failure_reasons": dict(sorted(failure_reasons.items(), key=lambda kv: -kv[1])),
        "failure_count": len(failures),
        "episode_count": len(episodes),
    }


def compare_metrics(baseline: dict[str, Any], candidate: dict[str, Any]) -> dict[str, Any]:
    keys = (
        "score_mean", "score_std", "score_worst", "success_rate",
        "timeout_rate", "illegal_actions", "bricks_cleared_mean",
    )
    return {
        key: round(float(candidate.get(key, 0)) - float(baseline.get(key, 0)), 4)
        for key in keys
    }


def evaluate_policy(
    policy_snapshot: str | Path,
    seeds: list[int],
    run_dir: str | Path,
    *,
    commit: str = "uncommitted",
    env_name: str = "breakout",
    split: str = "dev",
    sandbox_config: SandboxConfig | None = None,
    max_workers: int = 4,
    baseline: dict[str, Any] | None = None,
    previous_run_id: str | None = None,
    run_id: str | None = None,
    progress_callback=None,
    cancel_event=None,
    constraints: dict[str, Any] | None = None,
    env_options: dict | None = None,
    fitness_spec: dict | None = None,
) -> dict[str, Any]:
    def emit(payload: dict[str, Any]) -> None:
        if progress_callback is not None:
            try:
                progress_callback(payload)
            except Exception:
                pass

    policy_snapshot = Path(policy_snapshot).resolve()
    run_dir = Path(run_dir).resolve()
    logs_dir = run_dir / "logs"
    replays_dir = run_dir / "replays"
    raw_dir = run_dir / "raw"
    for d in (logs_dir, replays_dir, raw_dir, run_dir / "tests"):
        d.mkdir(parents=True, exist_ok=True)

    sandbox = SandboxExecutor(sandbox_config, cancel_event=cancel_event)
    started = time.time()
    run_id = run_id or time.strftime("%Y%m%d-%H%M%S") + f"-{int((time.time() % 1) * 1000):03d}"

    emit({"type": "tests_start", "run_id": run_id, "split": split})
    if cancel_event is not None and cancel_event.is_set():
        test_outcomes = []
    else:
        test_outcomes = [
            sandbox.run_policy_tests(policy_snapshot, run_dir / "tests"),
            sandbox.run_contract_checks(policy_snapshot, run_dir / "tests", env_name=env_name, env_options=env_options),
        ]
    tests_passed = bool(test_outcomes) and all(t.returncode == 0 and not t.timed_out for t in test_outcomes)
    tests_timed_out = any(t.timed_out for t in test_outcomes) or (cancel_event is not None and cancel_event.is_set())
    emit({"type": "tests_done", "run_id": run_id, "passed": tests_passed, "split": split})

    done_count = 0
    counter_lock = threading.Lock()

    def run_seed(seed: int) -> dict[str, Any]:
        nonlocal done_count
        ep_raw = raw_dir / f"seed_{seed}"
        if cancel_event is not None and cancel_event.is_set():
            summary = None
            cancelled_here = True
        else:
            summary = None
            outcome = sandbox.run_episode(
            policy_snapshot, seed, ep_raw, logs_dir,
            env_name=env_name, domain_shift=(split in ("holdout", "audit")), env_options=env_options,
        )
            cancelled_here = outcome.cancelled
        result_path = ep_raw / "episode_result.json"
        safe_result = (
            not cancelled_here
            and result_path.exists()
            and not result_path.is_symlink()
            and result_path.is_file()
            and result_path.stat().st_size <= 8 * 1024 * 1024
        )
        if safe_result:
            summary = json.loads(result_path.read_text(encoding="utf-8"))
        elif summary is None or cancelled_here:
            is_cancel = bool(cancelled_here or (cancel_event is not None and cancel_event.is_set()))
            stderr_tail = ""
            stderr_p = logs_dir / f"seed_{seed}.stderr.log"
            if stderr_p.exists():
                stderr_tail = stderr_p.read_text(encoding="utf-8", errors="replace")[-2000:]
            reason = "cancelled" if is_cancel else ("timeout" if tests_timed_out else "sandbox_error")
            summary = {
                "seed": seed, "score": 0, "steps": 0, "duration_sec": 0.0,
                "terminated": True, "truncated": (reason == "timeout"),
                "termination_reason": reason,
                "success": False, "illegal_actions": 0, "direction_flips": 0,
                "bricks_cleared": 0, "total_bricks": 0,
                "error": ("cancelled by operator" if is_cancel else "sandbox subprocess failed (stderr tail):") + "\n" + stderr_tail,
                "events": [], "trajectory": str(ep_raw / "trajectory.json"), "final_png": "",
            }
        else:
            stderr_tail = ""
            stderr_file = Path(ep_raw / "sandbox.stderr.log")
            if stderr_file.exists():
                stderr_tail = stderr_file.read_text(encoding="utf-8", errors="replace")[-1500:]
            if outcome.timed_out or tests_timed_out:
                reason = "timeout"
            elif not tests_passed:
                reason = "unit_test_failed"
            else:
                reason = "sandbox_error"
            summary = {
                "seed": seed,
                "score": 0,
                "steps": 0,
                "duration_sec": outcome.duration_sec,
                "terminated": True,
                "truncated": reason == "timeout",
                "termination_reason": reason,
                "success": False,
                "illegal_actions": 0,
                "direction_flips": 0,
                "bricks_cleared": 0,
                "total_bricks": 40,
                "error": (
                    f"sandbox returncode={outcome.returncode}, timed_out={outcome.timed_out}; "
                    f"tests_passed={tests_passed}. {stderr_tail}"
                ),
                "events": [],
                "trajectory": str(ep_raw / "trajectory.json"),
                "final_png": "",
            }
        summary["tests_passed"] = tests_passed
        if not tests_passed:
            summary["success"] = False
            if summary["termination_reason"] not in ("timeout", "cancelled"):
                summary["termination_reason"] = "unit_test_failed"
        traj = Path(summary["trajectory"])
        html_path = ""
        if traj.exists():
            html_path = str(
                export_replay_html(
                    traj,
                    replays_dir / f"seed_{seed}.html",
                    {"hypothesis": f"run_id={run_id}, commit={commit[:8]}"},
                )
            )
        summary["replay_html"] = html_path
        summary["log"] = str(logs_dir / f"seed_{seed}.log")
        summary["stderr_log"] = str(logs_dir / f"seed_{seed}.stderr.log")
        with counter_lock:
            done_count += 1
            done_so_far = done_count
        emit({
            "type": "seed_completed",
            "run_id": run_id,
            "seed": seed,
            "score": summary.get("score"),
            "reason": summary.get("termination_reason"),
            "steps": summary.get("steps"),
            "completed": done_so_far,
            "total": len(seeds),
            "split": split,
        })
        return summary

    emit({"type": "episodes_start", "run_id": run_id, "seeds": list(seeds), "count": len(seeds), "split": split})
    with ThreadPoolExecutor(max_workers=max(1, min(max_workers, len(seeds) or 1))) as pool:
        episodes = list(pool.map(run_seed, seeds))

    metrics = summarize_episodes(episodes)
    kpi_keys: set[str] = set()
    for ep in episodes:
        for k, v in (ep.get("kpis") or {}).items():
            if isinstance(v, (int, float)):
                kpi_keys.add(k)
    kpi_means = {
        k: round(sum(float((ep.get("kpis") or {}).get(k, 0.0)) for ep in episodes) / max(1, len(episodes)), 4)
        for k in sorted(kpi_keys)
    }
    fitness_val = compute_fitness({**metrics, "kpis": kpi_means}, fitness_spec) if fitness_spec else None
    violations = check_constraints(
        {"fitness": fitness_val, **metrics, **{f"kpi_{k}": v for k, v in kpi_means.items()}}, constraints
    ) if constraints else []

    result = {
        "run_id": run_id,
        "commit": commit,
        "environment": env_name,
        "split": split,
        "seeds": list(seeds),
        "action_contract": next((ep.get("action_spec") for ep in episodes if ep.get("action_spec")), ""),
        "domain_shift_applied": split in ("holdout", "audit"),
        **metrics,
        "tests_passed": tests_passed,
        "previous_run_id": previous_run_id,
        "logs": str(logs_dir),
        "replay": next((ep["replay_html"] for ep in episodes if ep.get("replay_html")), ""),
        "replays": [ep["replay_html"] for ep in episodes if ep.get("replay_html")],
        "replays_dir": str(replays_dir),
        "sandbox": sandbox.config.to_dict(),
        "network_isolated": sandbox.config.backend == "docker",
        "duration_sec": round(time.time() - started, 3),
        "platform": PLATFORM_VERSION,
        "cancelled": bool(cancel_event is not None and cancel_event.is_set()),
        "kpis": kpi_means,
        "constraint_violations": violations,
        "fitness": fitness_val,
        "episodes": episodes,
    }
    if baseline is not None:
        result["baseline_run_id"] = baseline.get("run_id")
        result["delta_vs_baseline"] = compare_metrics(baseline, result)
    (run_dir / "experiment.json").write_text(json.dumps(result, indent=2), encoding="utf-8")
    return result


def check_constraints(metrics: dict[str, Any], constraints: dict[str, Any] | None) -> list[str]:
    """Evaluate business hard constraints like {'success_rate>=0.5': True, 'kpi_on_time_rate>=0.5': True, ...}.

    Also accepts a dict of operator strings: {'on_time_rate': '>=0.50', 'illegal_actions': '<=0'}.
    Returns list of human-readable violation strings (empty = all satisfied).
    """
    if not constraints:
        return []
    violations: list[str] = []
    import operator
    ops = {">=": operator.ge, "<=": operator.le, ">": operator.gt, "<": operator.lt, "==": operator.eq}
    for expr_key, rule in constraints.items():
        if isinstance(rule, bool):
            if not rule:
                continue
            expr = str(expr_key)
            op_str = next((o for o in (">=", "<=", "==", ">", "<") if o in expr), None)
            if not op_str:
                continue
            name, threshold = expr.split(op_str, 1)
            op_fn = ops[op_str]
            target = float(threshold)
        elif isinstance(rule, str):
            name = str(expr_key).strip()
            text = rule.strip()
            op_str = next((o for o in (">=", "<=", "==", ">", "<") if text.startswith(o)), None)
            if not op_str:
                continue
            target = float(text[len(op_str):])
            op_fn = ops[op_str]
        else:
            continue
        key = name.strip()
        if not key.startswith("kpi_") and key not in metrics:
            key_pref = "kpi_" + key
            if key_pref in metrics:
                key = key_pref
        value = metrics.get(key)
        if value is None:
            continue
        try:
            if not op_fn(float(value), target):
                violations.append(f"{key}={value} violates {key} {op_str} {target}")
        except (TypeError, ValueError):
            violations.append(f"constraint check failed for {key}={value}")
    return violations
