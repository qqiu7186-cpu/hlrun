"""`hlrun` command-line interface."""

from __future__ import annotations

import argparse
import json
import subprocess
import time
import sys
from pathlib import Path

from .agent import CommandAgentClient, DemoAgent
from .orchestrator import (
    DEFAULT_AUDIT_SEEDS, DEFAULT_DEV_SEEDS, DEFAULT_HOLDOUT_SEEDS,
    ExperimentManager, parse_seeds,
)
from .report import write_reports
from .ledger import Ledger
from .sandbox import SandboxConfig


def _sandbox_from_args(args: argparse.Namespace) -> SandboxConfig:
    return SandboxConfig(
        backend=getattr(args, "sandbox", "local"),
        image=getattr(args, "image", "python:3.12-slim"),
        timeout_sec=float(getattr(args, "timeout_sec", 60.0)),
    )


def _print(data, as_json: bool = False) -> None:
    if as_json or not isinstance(data, str):
        print(json.dumps(data, ensure_ascii=False, indent=2) if not isinstance(data, str) else data)
    else:
        print(data)


def _cmd_doctor(args: argparse.Namespace) -> int:
    report: dict = {"python": sys.version.split()[0], "git": None, "sandbox_backend": args.sandbox, "docker": {}}
    try:
        report["git"] = subprocess.check_output(["git", "--version"], text=True).strip()
    except Exception as exc:
        report["git_error"] = str(exc)
    if args.sandbox == "docker":
        info = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"], capture_output=True, text=True, timeout=15)
        daemon_ok = info.returncode == 0
        report["docker"]["daemon_ok"] = daemon_ok
        report["docker"]["version"] = info.stdout.strip() if daemon_ok else info.stderr.strip()[:200]
        image_ok = False
        if daemon_ok:
            insp = subprocess.run(["docker", "image", "inspect", args.image], capture_output=True)
            image_ok = insp.returncode == 0
            if not image_ok and args.pull:
                pull = subprocess.run(["docker", "pull", args.image], capture_output=True, text=True, timeout=600)
                image_ok = pull.returncode == 0
        report["docker"]["image"] = args.image
        report["docker"]["image_present"] = image_ok
    ok = bool(report["git"]) and (args.sandbox != "docker" or (report["docker"].get("daemon_ok") and report["docker"].get("image_present")))
    report["ok"] = ok
    _print(report, as_json=True)
    return 0 if ok else 1


def build_parser() -> argparse.ArgumentParser:
    p = argparse.ArgumentParser(
        prog="hlrun",
        description="HLRun: an open-source sandbox where coding agents evolve Heuristic Systems in code.",
    )
    p.add_argument("--root", default=".hlrun", help="State directory for experiments (default: ./.hlrun)")
    p.add_argument("--json", action="store_true", help="Print machine-readable JSON output")
    sub = p.add_subparsers(dest="command_name", required=True)

    doctor = sub.add_parser("doctor", help="Check git, sandbox backend and Docker prerequisites")
    doctor.add_argument("--sandbox", choices=["local", "docker"], default="local")
    doctor.add_argument("--image", default="python:3.12-slim")
    doctor.add_argument("--pull", action="store_true", help="Pull the Docker image if missing")
    doctor.set_defaults(func=_cmd_doctor)

    exp = sub.add_parser("experiment", help="Create, run, list or report experiments")
    exp_sub = exp.add_subparsers(dest="experiment_cmd", required=True)

    create = exp_sub.add_parser("create", help="Create an experiment and run initial baseline (tagged v1)")
    create.add_argument("--env", default="breakout")
    create.add_argument("--policy", default=None, help="Path to initial heuristic_system directory (defaults to built-in template)")
    create.add_argument("--seeds", default=",".join(map(str, DEFAULT_DEV_SEEDS)), help="Dev seeds, e.g. 1,2,3 or 1..10")
    create.add_argument("--holdout-seeds", default=",".join(map(str, DEFAULT_HOLDOUT_SEEDS)))
    create.add_argument("--audit-seeds", default=",".join(map(str, DEFAULT_AUDIT_SEEDS)))
    create.add_argument("--name", default=None, help="Experiment id/name")
    create.add_argument("--sandbox", choices=["local", "docker"], default="local")
    create.add_argument("--image", default="python:3.12-slim")
    create.add_argument("--timeout-sec", type=float, default=60.0)
    create.add_argument("--max-steps", type=int, default=None, help="Override episode max_steps (pinned in manifest)")
    create.add_argument("--min-mean-delta", type=float, default=None)
    create.add_argument("--std-penalty", type=float, default=0.0)
    create.add_argument("--max-worst-regression", type=float, default=None)
    create.add_argument("--max-holdout-regression", type=float, default=None)
    create.add_argument("--no-holdout", action="store_true")
    create.add_argument("--max-env-steps", type=int, default=10_000_000)
    create.add_argument("--max-api-cost-usd", type=float, default=None)
    create.add_argument("--max-workers", type=int, default=4)
    create.add_argument("--constraints", default=None, help="JSON dict of hard business constraints")
    create.add_argument("--task-spec", default=None, help="Path to task_spec JSON file (declarative domain-agnostic training task)")

    def _create(args):
        mgr = ExperimentManager(args.root)
        ts_data = None
        env_for_create = args.env
        if args.task_spec:
            ts_data = json.loads(Path(args.task_spec).read_text(encoding="utf-8"))
            if ts_data.get("env") and env_for_create == "breakout":
                env_for_create = str(ts_data["env"])
        res = mgr.create(
            env_name=env_for_create,
            policy_dir=args.policy,
            seeds=parse_seeds(args.seeds, DEFAULT_DEV_SEEDS),
            holdout_seeds=[] if args.no_holdout else parse_seeds(args.holdout_seeds, DEFAULT_HOLDOUT_SEEDS),
            audit_seeds=[] if args.no_holdout else parse_seeds(args.audit_seeds, DEFAULT_AUDIT_SEEDS),
            sandbox_config=_sandbox_from_args(args),
            max_steps=args.max_steps,
            min_mean_delta=args.min_mean_delta,
            std_penalty=args.std_penalty,
            max_worst_regression=args.max_worst_regression,
            max_holdout_regression=args.max_holdout_regression,
            check_holdout=not args.no_holdout,
            max_env_steps=args.max_env_steps,
            max_api_cost_usd=args.max_api_cost_usd,
            max_workers=args.max_workers,
            experiment_id=args.name,
            constraints=json.loads(args.constraints) if args.constraints else None,
            task_spec=ts_data,
        )
        reports = write_reports(res["experiment_dir"])
        res["reports"] = reports
        _print(res, args.json)
        return 0

    create.set_defaults(func=_create)

    run = exp_sub.add_parser("run", help="Evaluate an experiment version (latest, vN or commit)")
    run.add_argument("experiment", nargs="?", default="latest")
    run.add_argument("--ref", default="latest", help="Version tag (v1, v2...), run_id, commit or 'latest'")
    run.add_argument("--split", choices=["dev", "smoke", "holdout", "audit"], default="dev")
    run.add_argument("--sandbox", choices=["local", "docker"], default=None)
    run.add_argument("--image", default=None)
    run.add_argument("--timeout-sec", type=float, default=60.0)

    def _run(args):
        mgr = ExperimentManager(args.root)
        exp_dir = mgr.resolve_experiment(args.experiment)
        sandbox_override = None
        if args.sandbox:
            m = json.loads((exp_dir / "manifest.json").read_text(encoding="utf-8"))
            base = m["sandbox"]
            base["backend"] = args.sandbox
            if args.image:
                base["image"] = args.image
            base["timeout_sec"] = args.timeout_sec
            sandbox_override = SandboxConfig(**base)
        res = mgr.run_evaluation(str(exp_dir), ref=args.ref, split=args.split, sandbox_config=sandbox_override)
        reports = write_reports(exp_dir)
        if args.split in ("holdout", "audit"):
            # Operator explicitly asked to inspect sealed holdout metrics.
            res = {k: v for k, v in res.items() if k != "_experiment_path"}
        _print(res, args.json or True)
        return 0

    run.set_defaults(func=_run)

    def _exp_list(args):
        mgr = ExperimentManager(args.root)
        names = sorted(d.name for d in mgr.experiments_root.iterdir() if (d / "manifest.json").exists())
        _print(names if names else "No experiments yet.", args.json)
        return 0

    lst = exp_sub.add_parser("list", help="List experiments")
    lst.set_defaults(func=_exp_list)

    def _exp_status(args):
        exp_dir = ExperimentManager(args.root).resolve_experiment(args.experiment)
        rows = Ledger(exp_dir).list_runs(10000)
        keys = ("run_id", "policy_version", "change_type", "accepted", "score_mean", "score_std", "score_worst", "complexity_score", "rejection_reason")
        _print([{k: r[k] for k in keys} for r in rows], True)
        return 0

    show = exp_sub.add_parser("status", aliases=["show"], help="Show version ledger for an experiment")
    show.add_argument("experiment", nargs="?", default="latest")
    show.set_defaults(func=_exp_status)

    agent = sub.add_parser("agent", help="Run coding agent evolution loops")
    agent_sub = agent.add_subparsers(dest="agent_cmd", required=True)
    imp = agent_sub.add_parser("improve", help="Run evidence -> proposal -> test/eval gate -> version evolution")
    imp.add_argument("experiment", nargs="?", default="latest")
    imp.add_argument("--max-iterations", type=int, default=5)
    imp.add_argument("--agent", choices=["demo", "command", "session", "api"], default=None, help="demo (offline pipeline fixture), command (headless CLI agent), or session (external coding-agent session bridge)")
    imp.add_argument("--command", default=None, help="Headless coding agent command; prompt is piped via stdin. E.g. 'claude -p' or 'codex exec -'")
    imp.add_argument("--session-dir", default=None, help="Bridge directory for external session-based coding agents (--agent session)")
    imp.add_argument("--session-timeout-sec", type=float, default=1800.0)
    imp.add_argument("--api-model", default="deepseek-chat", help="Model name for --agent api (e.g. deepseek-chat, gpt-4o-mini, qwen-plus)")
    imp.add_argument("--api-base-url", default=None, help="OpenAI-compatible base URL (e.g. https://api.deepseek.com/v1 or http://localhost:11434/v1)")
    imp.add_argument("--api-key-env", default="OPENAI_API_KEY", help="Environment variable name holding the API key")
    imp.add_argument("--constraints", default=None, help="JSON dict of hard constraint rules, e.g. '{\"kpi_on_time_rate\": \">=0.5\"}'")
    imp.add_argument("--agent-timeout-sec", type=float, default=900.0)
    imp.add_argument("--branches", type=int, default=1, help="Parallel competing hypotheses per iteration")
    imp.add_argument("--parent-strategy", choices=["best", "score_child_prop", "random"], default="best")
    imp.add_argument("--sandbox", choices=["local", "docker"], default=None)
    imp.add_argument("--image", default=None)
    imp.add_argument("--smoke-seeds", type=int, default=0, help="Optional cheap smoke-stage seed count before full dev eval")

    def _improve(args):
        if args.agent == "api":
            from .openai_agent import OpenAICompatAgent
            client = OpenAICompatAgent(model=args.api_model, base_url=args.api_base_url, api_key_env=args.api_key_env)
        elif args.agent == "session":
            from pathlib import Path as _Path
            from .session_agent import ExternalSessionAgent
            sdir = args.session_dir or str(_Path(args.root).resolve() / "hl_sessions" / f"session-{int(time.time())}")
            client = ExternalSessionAgent(sdir, timeout_sec=args.session_timeout_sec)
            print(f"External session bridge directory: {sdir}", flush=True)
        elif args.command:
            client = CommandAgentClient(args.command, timeout_sec=args.agent_timeout_sec)
        elif args.agent in (None, "demo"):
            client = DemoAgent()
        else:
            raise SystemExit("--agent command requires --command")
        mgr = ExperimentManager(args.root)
        exp_dir = mgr.resolve_experiment(args.experiment)
        sandbox_override = None
        if args.sandbox:
            m = json.loads((exp_dir / "manifest.json").read_text(encoding="utf-8"))
            base = m["sandbox"]
            base["backend"] = args.sandbox
            if args.image:
                base["image"] = args.image
            sandbox_override = SandboxConfig(**base)
        res = mgr.improve(
            str(exp_dir), agent_client=client, max_iterations=args.max_iterations,
            branches=args.branches, parent_strategy=args.parent_strategy,
            sandbox_config=sandbox_override, smoke_seeds_count=args.smoke_seeds,
            constraints=json.loads(args.constraints) if args.constraints else None,
        )
        res["reports"] = write_reports(exp_dir)
        _print(res, True)
        return 0

    imp.set_defaults(func=_improve)

    tsk = sub.add_parser("task", help="Inspect or export declarative task_spec templates")
    tsk_sub = tsk.add_subparsers(dest="task_cmd", required=True)
    tpre = tsk_sub.add_parser("presets", help="Print built-in task_spec presets (breakout, dispatch, Gymnasium CartPole/MountainCar)")

    def _task_presets(args):
        from .task_spec import PRESET_TASKS
        out = [p["task_spec"] for p in PRESET_TASKS]
        _print(out, True)
        return 0

    tpre.set_defaults(func=_task_presets)

    cmp = sub.add_parser("compare", help="Compare two versions: metrics delta, complexity, diff and replays")
    cmp.add_argument("ref_a")
    cmp.add_argument("ref_b")
    cmp.add_argument("--experiment", "-e", default="latest")
    cmp.add_argument("--show-diff", action="store_true")

    def _compare(args):
        res = ExperimentManager(args.root).compare(args.experiment, args.ref_a, args.ref_b)
        if not args.show_diff:
            res = {k: v for k, v in res.items() if k != "diff"}
        _print(res, True)
        return 0

    cmp.set_defaults(func=_compare)

    rep = sub.add_parser("report", help="Regenerate summary.csv, report.md and report.html dashboard")
    rep.add_argument("experiment", nargs="?", default="latest")
    rep.add_argument("--serve", action="store_true", help="Serve the report and replays over local HTTP")
    rep.add_argument("--host", default="127.0.0.1")
    rep.add_argument("--port", type=int, default=8765)

    def _report(args):
        mgr = ExperimentManager(args.root)
        exp_dir = mgr.resolve_experiment(args.experiment)
        paths = write_reports(exp_dir)
        _print(paths, True)
        if args.serve:
            from functools import partial
            from http.server import SimpleHTTPRequestHandler, ThreadingHTTPServer
            handler = partial(SimpleHTTPRequestHandler, directory=str(exp_dir))
            server = ThreadingHTTPServer((args.host, args.port), handler)
            url = f"http://{args.host}:{server.server_address[1]}/report.html"
            print(f"Serving HLRun dashboard at {url} (Ctrl+C to stop)", flush=True)
            try:
                server.serve_forever()
            except KeyboardInterrupt:
                pass
            finally:
                server.server_close()
        return 0

    rep.set_defaults(func=_report)

    web = sub.add_parser("web", help="Start the HLRun Web platform (interactive console, REST API, SSE and job queue)")
    web.add_argument("--host", default="127.0.0.1", help="Bind host (default 127.0.0.1 for local use)")
    web.add_argument("--port", type=int, default=8787, help="Bind port (default 8787)")
    web.add_argument("--max-concurrent-jobs", type=int, default=2, help="Maximum experiments running concurrently")
    web.add_argument("--no-browser", action="store_true", help="Do not open a browser window on startup")

    def _web(args):
        import webbrowser
        from .webapi.app import make_server

        srv = make_server(args.root, host=args.host, port=args.port, max_concurrent_jobs=args.max_concurrent_jobs)
        actual_port = srv.server_address[1]
        url = f"http://{args.host}:{actual_port}/"
        print(f"HLRun platform running at {url}", flush=True)
        print(f"  state root : {srv.manager.root}", flush=True)
        print(f"  jobs       : concurrency={srv.jobs.max_concurrent} (per-experiment FIFO serialization)", flush=True)
        print("  Press Ctrl+C to stop.", flush=True)
        if not args.no_browser:
            threading_timer = __import__("threading").Timer(0.8, lambda: webbrowser.open(url))
            threading_timer.daemon = True
            threading_timer.start()
        try:
            srv.serve_forever(poll_interval=0.2)
        except KeyboardInterrupt:
            print("\nShutting down HLRun platform...", flush=True)
        finally:
            srv.close()
            srv.shutdown()
            srv.server_close()
        return 0

    web.set_defaults(func=_web)
    return p


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    try:
        return int(args.func(args) or 0)
    except Exception as exc:
        if args.json:
            _print({"error": f"{type(exc).__name__}: {exc}"}, True)
        else:
            print(f"error: {type(exc).__name__}: {exc}", file=sys.stderr)
        return 2
