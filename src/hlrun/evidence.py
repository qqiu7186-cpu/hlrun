"""Compact, bounded evidence packs for coding agents (no raw-log flooding)."""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from .complexity import analyze_policy
from .versioning import ALLOWED_EXACT, FORBIDDEN_PATTERNS, PolicyRepo

FAILURE_EXPLANATIONS = {
    "early_termination": "Episode ended before the time/horizon limit — control target lost (e.g. angle/position out of bounds). Inspect state trajectory.",
    "return_below_target": "Episode survived to horizon but cumulative return was below success_min_return.",
    "time_limit": "Episode reached the configured horizon limit (treat as success unless success_min_return was not met).",
    "target_return_reached": "Episode cumulative return met or exceeded success_min_return.",
    "missed_ball": "Ball fell below paddle line. Inspect horizontal reaction speed, landing prediction and wall-bounce timing.",
    "timeout": "Episode reached max_steps before clearing bricks. Inspect repetitive vertical corridors or non-brick loops.",
    "policy_error": "Policy raised an exception. Read the traceback summary and fix defensive checks.",
    "unit_test_failed": "Unit or platform contract tests failed. Fix contract violations before tuning score.",
    "fallen": "Robot torso fell or tipped over. Inspect leg phase coordination, stance support width and excessive torque/stiffness driving oscillations.",
    "insufficient_progress": "Robot stayed upright but failed to reach target forward distance. Inspect stride amplitude, foot slip and anti-phase leg coordination.",
    "sandbox_error": "Process crashed or failed outside policy logic.",
}


def _trim_middle(text: str, limit: int = 1800, edge: int = 600) -> str:
    if len(text) <= limit:
        return text
    return text[:edge] + f"\n... [{len(text) - 2 * edge} chars trimmed] ...\n" + text[-edge:]


def _load_experiment(run_row: dict[str, Any]) -> dict[str, Any]:
    path = run_row.get("experiment_json")
    if path and Path(path).exists():
        return json.loads(Path(path).read_text(encoding="utf-8"))
    return {}


def build_evidence(
    *,
    ledger,
    repo: PolicyRepo,
    parent_run: dict[str, Any],
    baseline_run: dict[str, Any],
    run_dir: Path,
    budget: dict[str, Any],
    max_journal_chars: int = 5000,
) -> dict[str, Any]:
    """Build an agent-safe evidence pack.

    Security invariants:
      - Only `dev` (or `smoke`) evaluation numbers are included.
      - Holdout/audit scores and seeds are NEVER placed into this structure.
      - Stdout/stderr tails and diffs are length-bounded.
    """
    parent_exp = _load_experiment(parent_run)
    base_exp = _load_experiment(baseline_run)
    episodes = parent_exp.get("episodes", [])
    total_failures = max(1, sum(1 for ep in episodes if not ep.get("success")))

    failure_classes = []
    for reason, count in list((parent_run.get("failure_reasons") or {}).items())[:3]:
        reps = [ep for ep in episodes if ep.get("termination_reason") == reason and not ep.get("success")][:2]
        failure_classes.append(
            {
                "reason": reason,
                "count": count,
                "share_of_failures": round(count / total_failures, 3),
                "meaning": FAILURE_EXPLANATIONS.get(reason, "Inspect representative replays."),
                "representative_seeds": [ep["seed"] for ep in reps],
                "replay_html": [ep.get("replay_html", "") for ep in reps if ep.get("replay_html")],
                "final_frames_png": [ep.get("final_png", "") for ep in reps if ep.get("final_png")],
            }
        )

    worst = sorted(episodes, key=lambda ep: ep.get("score", 0))[:3]
    worst_cases = [
        {
            "seed": ep["seed"],
            "score": ep["score"],
            "reason": ep.get("termination_reason"),
            "steps": ep.get("steps"),
            "bricks_cleared": ep.get("bricks_cleared"),
            "replay_html": ep.get("replay_html", ""),
            "final_png": ep.get("final_png", ""),
            "stderr_excerpt": _trim_middle(ep.get("error") or "", 800, 300) if ep.get("error") else "",
        }
        for ep in worst
    ]

    # Recent accepted structural lessons (never raw transcripts).
    recent_lessons = [
        {
            "version": r.get("policy_version"),
            "change_type": r.get("change_type"),
            "score_mean": r.get("score_mean"),
            "hypothesis": (r.get("hypothesis") or "")[:260],
            "complexity_score": r.get("complexity_score"),
        }
        for r in ledger.list_runs(limit=500)
        if r.get("accepted") and r.get("run_id") != parent_run.get("run_id")
    ][-4:]

    complexity = analyze_policy(repo.path)
    baseline_commit = baseline_run.get("git_commit", "")
    diff_vs_baseline = ""
    if baseline_commit and repo.resolve_commit("HEAD") != repo.resolve_commit(baseline_commit):
        diff_vs_baseline = _trim_middle(repo.diff(baseline_commit, "HEAD"), limit=6000, edge=2800)

    parent_dev = {
        "score_mean": parent_run.get("score_mean"),
        "score_std": parent_run.get("score_std"),
        "score_worst": parent_run.get("score_worst"),
        "score_best": parent_run.get("score_best"),
        "success_rate": parent_run.get("success_rate"),
        "timeout_rate": parent_run.get("timeout_rate"),
        "illegal_actions": parent_run.get("illegal_actions"),
        "direction_flips_mean": parent_exp.get("direction_flips_mean"),
        "bricks_cleared_mean": parent_exp.get("bricks_cleared_mean"),
        "policy_time_ms_mean": parent_exp.get("policy_time_ms_mean"),
        "failure_reasons": parent_run.get("failure_reasons"),
        "business_kpis": parent_exp.get("kpis", {}),
        "tests_passed": parent_run.get("tests_passed"),
        "complexity": {
            "score": parent_run.get("complexity_score"),
            "loc": parent_run.get("loc"),
        },
    }
    baseline_dev = {
        "version": baseline_run.get("policy_version"),
        "score_mean": baseline_run.get("score_mean"),
        "score_std": baseline_run.get("score_std"),
        "success_rate": baseline_run.get("success_rate"),
        "failure_reasons": baseline_run.get("failure_reasons"),
    }

    manifest_data: dict = {}
    mpath = ledger.root / "manifest.json"
    if mpath.exists():
        try:
            manifest_data = json.loads(mpath.read_text(encoding="utf-8"))
        except Exception:
            manifest_data = {}
    ts_cfg = manifest_data.get("task_spec") or {}
    parent_dev["fitness"] = parent_run.get("fitness")
    if ts_cfg.get("fitness_metric"):
        parent_dev["fitness_metric"] = ts_cfg["fitness_metric"]
        parent_dev["direction"] = ts_cfg.get("direction", "maximize")
    evidence = {
        "schema_version": 1,
        "environment": {
            "name": parent_exp.get("environment", "breakout"),
            "observation_contract": (parent_exp.get("action_contract") or "act(observation: dict) -> int in {-1, 0, 1}") + "; reset() takes NO seed argument",
            "manifest_note": "Physics, max_steps, scoring and holdout/audit seeds are owned by the platform and pinned.",
        },
        "parent": {
            "version": parent_run.get("policy_version"),
            "run_id": parent_run.get("run_id"),
            "git_commit": parent_run.get("git_commit"),
            "metrics_dev": parent_dev,
        },
        "baseline_v1_dev": baseline_dev,
        "delta_vs_v1_dev": {
            "score_mean": round((parent_dev["score_mean"] or 0) - (baseline_dev["score_mean"] or 0), 3),
            "success_rate": round((parent_dev["success_rate"] or 0) - (baseline_dev["success_rate"] or 0), 4),
        },
        "top_failure_classes": failure_classes,
        "worst_episodes": worst_cases,
        "recent_accepted_lessons": recent_lessons,
        "dead_ends_do_not_repeat": ledger.dead_ends(limit=6),
        "current_complexity": {k: v for k, v in complexity.items() if k != "per_file"},
        "current_memory_md": _combined_memory(repo.path, ledger.get_meta("probe_history", [])),
        "recent_probe_findings": ledger.get_meta("probe_history", [])[-5:],
        "diff_vs_v1": diff_vs_baseline,
        "budget": budget,
        "journal_tail_jsonl": ledger.journal_tail(max_journal_chars),
        "allowed_to_modify": {
            "exact": sorted(ALLOWED_EXACT),
            "patterns": ["tests/test_*.py (regression tests)", "tests/probe_*.py (diagnostic probe scripts)", "new root-level *.py modules", "memory.md (cross-round explicit memory)"],
            "forbidden_patterns": list(FORBIDDEN_PATTERNS),
        },
        "task_objective": task_objective_block(manifest_data),
        "domain_context": (manifest_data.get("task_spec") or {}).get("domain_prompt", ""),
        "business_hard_constraints": evidence_constraints(baseline_run, ledger),
        "rules": [
            "Edit files directly in the repository working directory, then return the required JSON proposal.",
            "Only touch allowed files; scoring, environment physics, max_steps, holdout seeds and platform code are off-limits.",
            "Policy modules must be pure computation on observation: no file I/O, os.environ, network, subprocess, ctypes, eval/exec or open().",
            "Do not memorize seeds or trajectories: policies never receive the environment seed.",
            "Never hardcode a seed table or specific episode action list. Generalize across unseen seeds.",
            "Do not weaken tests to make them pass. Platform runs immutable contract checks in addition to repo tests.",
            "Prefer one falsifiable structural hypothesis per iteration, and add a regression test for the failure you target.",
            "memory.md is part of the Heuristic System: maintain cross-round facts, proven mechanisms and falsified hypotheses there (and compress stale notes).",
            "If you need environment measurements before editing policy code, set change_type='probe' and write a measurement script tests/probe_<name>.py (it runs inside the sandbox; set HLPROBE_ENV_STEPS=<steps> and print concise findings).",
            "Do not repeat an entry from dead_ends_do_not_repeat with the same root hypothesis and signature.",
        ],
        "proposal_schema": {
            "diagnosis": "What specifically failed, citing evidence numbers or failure classes",
            "hypothesis": "One falsifiable mechanism that explains why the edit improves generalization",
            "change_type": "structural | scalar | refactor | probe",
            "signature": "short_snake_case_id_for_dedup",
            "changed_files": ["list of relative paths actually edited"],
            "expected_metric": "Which dev metric should move and roughly by how much",
        },
    }
    return evidence


def write_evidence(evidence: dict[str, Any], run_dir: str | Path) -> tuple[Path, Path]:
    run_dir = Path(run_dir)
    run_dir.mkdir(parents=True, exist_ok=True)
    json_path = run_dir / "evidence.json"
    json_path.write_text(json.dumps(evidence, ensure_ascii=False, indent=2), encoding="utf-8")

    p = evidence["parent"]["metrics_dev"]
    lines = [
        f"# Evidence Pack — {evidence['parent']['version']}",
        "",
        "## Current dev metrics",
        f"- mean={p['score_mean']} std={p['score_std']} worst={p['score_worst']} success_rate={p['success_rate']} timeout_rate={p['timeout_rate']}",
        f"- failure_reasons={json.dumps(p['failure_reasons'], ensure_ascii=False)}",
        f"- baseline v1 mean={evidence['baseline_v1_dev']['score_mean']} (delta {evidence['delta_vs_v1_dev']['score_mean']:+})",
        "",
        "## Top failure classes",
    ]
    for fc in evidence["top_failure_classes"]:
        lines.append(f"- **{fc['reason']}** ({fc['count']} cases, {fc['share_of_failures']:.0%} of failures): {fc['meaning']}")
        for path in fc["replay_html"]:
            lines.append(f"  - Replay: `{path}`")
    lines.append("\n## Dead ends (do not repeat)")
    for d in evidence["dead_ends_do_not_repeat"]:
        lines.append(f"- `{d['signature'] or d['run_id']}`: {d['rejection_reason']} | feedback: {d.get('feedback', '')[:180]}")
    lines.append("\n## Allowed files")
    lines.append(", ".join(evidence["allowed_to_modify"]["exact"]) + ", tests/*.py, new root *.py modules")
    md_path = run_dir / "evidence.md"
    md_path.write_text("\n".join(lines) + "\n", encoding="utf-8")
    return json_path, md_path


def _read_hs_memory(repo_path: Path) -> str:
    p = Path(repo_path) / "memory.md"
    if not p.exists():
        return "(HS memory.md 尚未创建；建议创建它来维护跨轮显式记忆)"
    text = p.read_text(encoding="utf-8")
    return text if len(text) <= 6000 else text[:2000] + "\n...[memory 超长已截断，请本轮压缩精简]...\n" + text[-3900:]


def _combined_memory(repo_path: Path, probe_history: list[dict]) -> str:
    base = _read_hs_memory(repo_path)
    latest_probe_mem = ""
    for item in reversed(probe_history or []):
        if item.get("memory_after_probe"):
            latest_probe_mem = item["memory_after_probe"]
            break
    if latest_probe_mem and latest_probe_mem.strip() != base.strip():
        combined = latest_probe_mem
    else:
        combined = base
    return combined if len(combined) <= 6000 else combined[:2000] + "\n...[memory 超长已截断，请压缩]...\n" + combined[-3900:]


def evidence_constraints(baseline_run: dict, ledger) -> list[str]:
    out = ["硬业务约束必须同时满足（违反即一票否决回滚），同时注意隐藏留出集也会校验约束，不要牺牲泛化去钻 dev 漏洞。"]
    # Pull constraint strings from manifest via experiment dir sibling of ledger
    manifest_path = ledger.root / "manifest.json"
    if manifest_path.exists():
        try:
            import json as _json
            m = _json.loads(manifest_path.read_text(encoding="utf-8"))
            c = m.get("constraints") or {}
            if c:
                out.append("当前硬性约束列表: " + ", ".join(str(k) for k in c.keys()))
            else:
                out.append("当前实验未配置额外硬约束；但失败原因（deadline_misses / fallen / missed_ball / timeout）应尽量减少。")
        except Exception:
            pass
    return out


def task_objective_block(manifest: dict) -> dict:
    ts = manifest.get("task_spec") or {}
    th = manifest.get("thresholds") or {}
    return {
        "fitness_metric": ts.get("fitness_metric", "score_mean"),
        "direction": ts.get("direction", "maximize"),
        "success_min_return": ts.get("success_min_return"),
        "min_improvement_pct": th.get("min_improvement_pct"),
        "min_mean_delta": th.get("min_mean_delta"),
        "note": (
            "fitness 已按优化方向归一化为越大越好（若 direction='minimize'，fitness = -指标值），"
            "晋升要求 fitness 提升达到阈值并满足硬约束，同时通过隐藏留出集。"
        ),
    }
