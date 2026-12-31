"""Zero-dependency HTTP JSON API, SSE hub, and SPA static server for HLRun."""

from __future__ import annotations

import difflib
import json
import mimetypes
import os
import subprocess
import sys
import threading
import time
import traceback
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from typing import Any
from urllib.parse import parse_qs, unquote, urlsplit

from .. import __version__
from ..orchestrator import (
    DEFAULT_AUDIT_SEEDS, DEFAULT_DEV_SEEDS, DEFAULT_HOLDOUT_SEEDS,
    ExperimentManager, parse_seeds,
)
from ..report import write_reports
from ..sandbox import SRC_ROOT, SandboxConfig
from ..versioning import PolicyRepo, PolicyRepoError, is_path_allowed
from .jobs import ACTIVE_STATES, JobManager

WEB_STATIC_DIR = SRC_ROOT / "hlrun" / "web_static"

_MIME_OVERRIDES = {
    ".html": "text/html; charset=utf-8",
    ".js": "text/javascript; charset=utf-8",
    ".mjs": "text/javascript; charset=utf-8",
    ".css": "text/css; charset=utf-8",
    ".json": "application/json; charset=utf-8",
    ".svg": "image/svg+xml",
    ".png": "image/png",
    ".ico": "image/x-icon",
    ".woff2": "font/woff2",
}


def _list_snapshot_files(snap: Path, max_bytes: int = 64 * 1024) -> dict[str, str]:
    files: dict[str, str] = {}
    if not snap.is_dir():
        return files
    for p in sorted(snap.rglob("*")):
        if not p.is_file() or p.is_symlink():
            continue
        rel = p.relative_to(snap).as_posix()
        if "__pycache__" in rel or not (rel.endswith((".py", ".yaml", ".yml", ".md", ".txt", ".json"))):
            continue
        if p.stat().st_size > max_bytes:
            continue
        files[rel] = p.read_text(encoding="utf-8", errors="replace")
    return files


def _snapshot_diff(a: Path, b: Path) -> str:
    files_a = _list_snapshot_files(a)
    files_b = _list_snapshot_files(b)
    out: list[str] = []
    for rel in sorted(set(files_a) | set(files_b)):
        la = files_a.get(rel, "").splitlines(keepends=True)
        lb = files_b.get(rel, "").splitlines(keepends=True)
        out.extend(difflib.unified_diff(la, lb, fromfile=f"a/{rel}", tofile=f"b/{rel}"))
    return "".join(out)


def _public_run(row: dict[str, Any], include_episodes: bool = False) -> dict[str, Any]:
    proposal = dict(row.get("proposal") or {})
    proposal.pop("agent_stdout_tail", None)
    keys = (
        "run_id", "parent_run_id", "policy_version", "git_commit", "diff_identifier", "change_type",
        "status", "accepted", "split", "seeds", "score_mean", "score_std", "score_worst", "score_best",
        "success_rate", "timeout_rate", "illegal_actions", "environment_steps", "wall_clock_seconds",
        "tests_passed", "failure_reasons", "complexity_score", "loc", "diagnosis", "hypothesis",
        "rejection_reason", "created_at", "cost_usd", "kpis", "constraint_violations",
    )
    d = {k: row.get(k) for k in keys}
    d["signature"] = proposal.get("signature", "")
    d["proposal"] = proposal
    if include_episodes:
        exp_path = Path(row.get("experiment_json") or "")
        episodes = []
        if exp_path.exists() and exp_path.is_file() and not exp_path.is_symlink():
            try:
                data = json.loads(exp_path.read_text(encoding="utf-8"))
                for ep in data.get("episodes", []):
                    episodes.append({
                        "seed": ep.get("seed"), "score": ep.get("score"),
                        "termination_reason": ep.get("termination_reason"), "success": bool(ep.get("success")),
                        "bricks_cleared": ep.get("bricks_cleared"), "steps": ep.get("steps"),
                        "direction_flips": ep.get("direction_flips"),
                        "events": (ep.get("events") or [])[-24:],
                    })
            except Exception:
                pass
        d["episodes"] = episodes
        d["tests_pass_rate"] = (1.0 if d["tests_passed"] else 0.0) if d["tests_passed"] is not None else None
    return d


def _summary_row(row: dict[str, Any] | None) -> dict[str, Any] | None:
    if not row:
        return None
    keys = ("run_id", "policy_version", "score_mean", "score_std", "score_worst", "score_best", "success_rate", "timeout_rate", "failure_reasons", "complexity_score", "tests_passed")
    return {k: row.get(k) for k in keys}


def build_experiment_summary(manager: ExperimentManager, jobs: JobManager, exp_dir: Path) -> dict[str, Any]:
    from ..ledger import Ledger

    manifest = json.loads((exp_dir / "manifest.json").read_text(encoding="utf-8"))
    ledger = Ledger(exp_dir)
    best = ledger.get_run(ledger.get_meta("best_run_id", ""))
    baseline = next((r for r in ledger.list_runs(100000) if r["change_type"] == "baseline"), None)
    runs = ledger.list_runs(100000)
    accepted = [r for r in runs if r["accepted"] and r["split"] == "dev"]
    best_holdout = ledger.get_holdout(best["run_id"]) if best else None
    active_jobs = jobs.active_jobs_for_experiment(exp_dir.name)
    max_env_steps = (manifest.get("budgets") or {}).get("max_env_steps")
    total_steps = ledger.total_environment_steps()
    return {
        "experiment_id": exp_dir.name,
        "environment": manifest.get("environment", "breakout"),
        "task_spec": manifest.get("task_spec", {}),
        "created_at": manifest.get("created_at"),
        "champion_version": ledger.get_meta("champion_version", "v1"),
        "champion": _summary_row(best),
        "baseline": _summary_row(baseline),
        "operator_holdout_champion": (
            {k: best_holdout[k] for k in ("score_mean", "score_std", "score_worst", "success_rate", "timeout_rate", "failure_reasons")}
            if best_holdout else None
        ),
        "accepted_count": len(accepted),
        "rejected_count": len([r for r in runs if not r["accepted"] and r["change_type"] != "operator_eval"]),
        "run_count": len(runs),
        "total_environment_steps": total_steps,
        "max_environment_steps": max_env_steps,
        "budget_ratio": min(1.0, total_steps / max_env_steps) if max_env_steps else None,
        "total_api_cost_usd": round(ledger.total_api_cost_usd(), 4),
        "max_api_cost_usd": (manifest.get("budgets") or {}).get("max_api_cost_usd"),
        "sandbox_backend": (manifest.get("sandbox") or {}).get("backend", "local"),
        "sandbox_image": (manifest.get("sandbox") or {}).get("image"),
        "dev_seeds": manifest.get("seeds", []),
        "holdout_count": len(manifest.get("holdout_seeds") or []),
        "active_jobs": [{"job_id": j["job_id"], "status": j["status"], "type": j["type"], "progress": j.get("progress")} for j in active_jobs],
        "busy": len(active_jobs) > 0,
    }


class PlatformHTTPServer(ThreadingHTTPServer):
    daemon_threads = True
    allow_reuse_address = True
    block_on_close = False

    def handle_error(self, request: Any, client_address: Any) -> None:
        exc = sys.exc_info()[1]
        if isinstance(exc, (ConnectionResetError, BrokenPipeError, TimeoutError)):
            return
        super().handle_error(request, client_address)

    def __init__(self, server_address: tuple[str, int], root_dir: str | Path, max_concurrent_jobs: int = 2, web_static_dir: Path | None = None):
        super().__init__(server_address, HLRunRequestHandler)
        self.manager = ExperimentManager(root_dir)
        self.jobs = JobManager(self.manager, max_concurrent=max_concurrent_jobs)
        self.web_static_dir = (web_static_dir or WEB_STATIC_DIR).resolve()
        self._stopping = threading.Event()
        self._sys_cache: tuple[float, dict[str, Any]] = (0.0, {})

    def system_info(self) -> dict[str, Any]:
        now = time.time()
        cached = self._sys_cache[1]
        if now - self._sys_cache[0] >= 15 or not cached:
            docker_ok = False
            try:
                p = subprocess.run(["docker", "info", "--format", "{{.ServerVersion}}"], capture_output=True, text=True, timeout=4)
                docker_ok = p.returncode == 0
            except Exception:
                docker_ok = False
            self._sys_cache = (
                now,
                {
                    "ok": True,
                    "version": __version__,
                    "platform": "HLRun",
                    "root": str(self.manager.root),
                    "python": sys.version.split()[0],
                    "web_static_built": (self.web_static_dir / "index.html").exists(),
                    "docker_available": docker_ok,
                    "environments": ["breakout", "ant", "dispatch"],
                    "sandbox_backends": ["local", "docker"],
                },
            )
        info = dict(self._sys_cache[1])
        with self.jobs._lock:
            active_count = sum(1 for j in self.jobs._jobs.values() if j["status"] in ("running", "cancelling"))
            queued_count = sum(1 for j in self.jobs._jobs.values() if j["status"] == "queued")
        info["scheduler"] = {"max_concurrent": self.jobs.max_concurrent, "active": active_count, "queued": queued_count}
        return info

    def close(self) -> None:
        self._stopping.set()
        self.jobs.close()


def make_server(root_dir: str | Path = ".hlrun", host: str = "127.0.0.1", port: int = 8787, max_concurrent_jobs: int = 2, web_static_dir: Path | None = None) -> PlatformHTTPServer:
    return PlatformHTTPServer((host, int(port)), root_dir, max_concurrent_jobs=max_concurrent_jobs, web_static_dir=web_static_dir)


class HLRunRequestHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    server_version = "HLRunWeb/0.1"

    # ---------------- low-level helpers ----------------
    def log_message(self, fmt: str, *args) -> None:
        msg = fmt % args
        if os.environ.get("HLRUN_WEB_DEBUG") == "1" and "/api/events" not in msg:
            sys.stderr.write(f"[webapi] {self.address_string()} {msg}\n")

    def _cors(self) -> None:
        self.send_header("Access-Control-Allow-Origin", "*")
        self.send_header("Access-Control-Allow-Methods", "GET, POST, OPTIONS")
        self.send_header("Access-Control-Allow-Headers", "Content-Type")

    def send_json(self, data: Any, status: int = 200) -> None:
        body = json.dumps(data, ensure_ascii=False, default=str).encode("utf-8")
        self.send_response(status)
        self.send_header("Content-Type", "application/json; charset=utf-8")
        self.send_header("Content-Length", str(len(body)))
        self.send_header("Cache-Control", "no-store")
        self._cors()
        self.end_headers()
        if not getattr(self, "_head_only", False):
            self.wfile.write(body)

    def send_bytes(self, data: bytes, content_type: str, status: int = 200, cache: str = "no-cache") -> None:
        self.send_response(status)
        self.send_header("Content-Type", content_type)
        self.send_header("Content-Length", str(len(data)))
        self.send_header("Cache-Control", cache)
        self._cors()
        self.end_headers()
        if not getattr(self, "_head_only", False):
            self.wfile.write(data)

    def _check_write_origin(self) -> bool:
        origin = self.headers.get("Origin")
        if not origin:
            return True
        host = urlsplit(origin).hostname or ""
        if host not in ("127.0.0.1", "localhost", "::1"):
            self.send_json({"error": "Cross-origin write requests are forbidden on the local platform"}, status=403)
            return False
        return True

    def read_json(self) -> dict[str, Any]:
        length = int(self.headers.get("Content-Length") or 0)
        if length > 16 * 1024 * 1024:
            raise ValueError("Request body too large (max 16 MiB)")
        if length == 0:
            return {}
        raw = self.rfile.read(length)
        try:
            obj = json.loads(raw.decode("utf-8"))
        except Exception as exc:
            raise ValueError(f"Invalid JSON body: {exc}") from exc
        if not isinstance(obj, dict):
            raise ValueError("JSON body must be an object")
        return obj

    # ---------------- HTTP verbs ----------------
    def do_OPTIONS(self) -> None:
        self.send_response(204)
        self.send_header("Content-Length", "0")
        self._cors()
        self.end_headers()

    def do_HEAD(self) -> None:
        self._head_only = True
        try:
            self.do_GET()
        finally:
            self._head_only = False

    def do_GET(self) -> None:
        try:
            split = urlsplit(self.path)
            path = split.path
            if path.startswith("/api/"):
                self._handle_api_get(path, parse_qs(split.query))
            else:
                self._serve_static(path)
        except BrokenPipeError:
            pass
        except Exception as exc:
            self._safe_error(exc)

    def do_POST(self) -> None:
        try:
            if not self._check_write_origin():
                return
            split = urlsplit(self.path)
            path = split.path
            if not path.startswith("/api/"):
                self.send_json({"error": "POST only supported on /api/*"}, status=404)
                return
            body = self.read_json()
            self._handle_api_post(path, body)
        except BrokenPipeError:
            pass
        except Exception as exc:
            self._safe_error(exc)

    def _safe_error(self, exc: Exception) -> None:
        if isinstance(exc, (ValueError, FileExistsError)):
            status = 400
        elif isinstance(exc, KeyError):
            status = 404
        elif isinstance(exc, FileNotFoundError):
            status = 404
        else:
            status = 500
            traceback.print_exc()
        try:
            self.send_json({"error": f"{type(exc).__name__}: {exc}"}, status=status)
        except (BrokenPipeError, ConnectionResetError):
            pass

    # ---------------- serializers ----------------
    @property
    def _srv(self) -> PlatformHTTPServer:
        return self.server  # type: ignore[return-value]

    def _exp_dir(self, exp_id: str) -> Path:
        if "/" in exp_id or "\\" in exp_id or ".." in exp_id:
            raise ValueError("Invalid experiment id")
        return self._srv.manager.resolve_experiment(exp_id)

    # ---------------- GET routes ----------------
    def _handle_api_get(self, path: str, query: dict[str, list[str]]) -> None:
        mgr, jobs = self._srv.manager, self._srv.jobs
        parts = [unquote(p) for p in path.split("/") if p]

        if path == "/api/agent/env-status":
            import os as _os
            self.send_json({
                "DEEPSEEK_API_KEY": bool(_os.environ.get("DEEPSEEK_API_KEY")),
                "OPENAI_API_KEY": bool(_os.environ.get("OPENAI_API_KEY")),
                "DASHSCOPE_API_KEY": bool(_os.environ.get("DASHSCOPE_API_KEY")),
                "MOONSHOT_API_KEY": bool(_os.environ.get("MOONSHOT_API_KEY")),
            })
            return
        if path == "/api/health":
            self.send_json(self._srv.system_info())
            return
        if path == "/api/system":
            self.send_json(self._srv.system_info())
            return
        if path == "/api/task-presets":
            from hlrun.task_spec import PRESET_TASKS
            from hlrun.sandbox import SRC_ROOT
            import os as _os
            gym_py = Path.cwd() / ".venv-gym" / "bin" / "python"
            gym_ready = gym_py.exists() or _os.path.exists(str(SRC_ROOT.resolve().parent / ".venv-gym" / "bin" / "python"))
            self.send_json({"presets": PRESET_TASKS, "gym_ready": gym_ready})
            return
        if path == "/api/template":
            req_env = (query.get("env") or ["breakout"])[0]
            if req_env.startswith("gym:"):
                req_env = "generic"
            if ":" in req_env:
                req_env = "dispatch"
            if req_env not in ("breakout", "ant", "dispatch", "generic"):
                raise ValueError("env must be breakout, ant, dispatch or generic")
            from hlrun.sandbox import SRC_ROOT
            template = SRC_ROOT / "hlrun" / "templates" / ("dispatch_policy" if req_env == "dispatch" else ("ant_policy" if req_env == "ant" else ("generic_policy" if req_env == "generic" else "default_policy")))
            files = {}
            for p in sorted(template.rglob("*")):
                if p.is_file() and "__pycache__" not in p.parts:
                    files[p.relative_to(template).as_posix()] = p.read_text(encoding="utf-8")
            self.send_json({
                "files": files,
                "defaults": {
                    "env": req_env, "seeds": "1..10", "holdout_seeds": "1000..1009", "audit_seeds": "2000..2009",
                    "min_mean_delta": (5.0 if req_env == "ant" else (2.0 if req_env != "generic" else None)), "max_worst_regression": (0.0 if req_env != "generic" else None), "max_holdout_regression": (80.0 if req_env == "ant" else (25.0 if req_env != "generic" else None)),
                    "max_iterations": 3, "branches": 1, "max_env_steps": 10_000_000, "max_workers": 4,
                    "sandbox": "local", "image": "python:3.12-slim", "agent": "demo", "command": "claude -p --output-format json --permission-mode acceptEdits",
                },
                "physics": ({"max_steps": 400, "action_dim": 8, "target_distance_m": 6.5, "domain_randomization": True, "domain_shift_holdout": True} if req_env == "ant" else {"max_steps": 3600, "paddle_max_speed": 4.6, "paddle_width": 58, "ball_speed_start": 5.6, "brick_count": 40}),
            })
            return
        if path == "/api/overview":
            exp_dirs = sorted(
                (d for d in mgr.experiments_root.iterdir() if (d / "manifest.json").exists() and (d / "ledger.sqlite").exists()),
                key=lambda d: d.stat().st_mtime, reverse=True,
            )
            summaries = [build_experiment_summary(mgr, jobs, d) for d in exp_dirs[:60]]
            job_list = jobs.list_jobs()
            active = [j for j in job_list if j["status"] in ACTIVE_STATES]
            best_gain = max(
                ((s["champion"]["score_mean"] or 0) - (s["baseline"]["score_mean"] or 0) for s in summaries if s["champion"] and s["baseline"]),
                default=0.0,
            )
            self.send_json({
                "system": self._srv.system_info(),
                "totals": {
                    "experiments": len(summaries),
                    "active_jobs": len([j for j in active if j["status"] in ("running", "cancelling")]),
                    "queued_jobs": len([j for j in active if j["status"] == "queued"]),
                    "total_accepted_versions": sum(s["accepted_count"] for s in summaries),
                    "total_env_steps": sum(s["total_environment_steps"] for s in summaries),
                    "best_improvement": round(best_gain, 2),
                },
                "experiments": summaries,
                "recent_jobs": job_list[:20],
            })
            return
        if path == "/api/experiments":
            exp_dirs = sorted(
                (d for d in mgr.experiments_root.iterdir() if (d / "manifest.json").exists() and (d / "ledger.sqlite").exists()),
                key=lambda d: d.stat().st_mtime, reverse=True,
            )
            self.send_json({"experiments": [build_experiment_summary(mgr, jobs, d) for d in exp_dirs]})
            return
        if path == "/api/jobs":
            self.send_json({"jobs": jobs.list_jobs()})
            return
        if path == "/api/events":
            self._serve_sse()
            return

        if parts[:2] == ["api", "jobs"] and len(parts) >= 3:
            job_id = parts[2]
            job = jobs.get_job(job_id)
            if not job:
                raise KeyError(f"Job {job_id} not found")
            if len(parts) == 3:
                self.send_json(job)
                return
            if parts[3] == "events":
                after = int((query.get("after_seq") or ["0"])[0])
                self.send_json({"events": jobs.get_events(job_id, after_seq=after)})
                return

        if parts[:2] == ["api", "experiments"] and len(parts) >= 3:
            exp_id = parts[2]
            exp_dir = self._exp_dir(exp_id)
            real_id = exp_dir.name
            if len(parts) == 3:
                from ..ledger import Ledger
                ledger = Ledger(exp_dir)
                repo = PolicyRepo(exp_dir / "policy")
                runs = ledger.list_runs(100000)
                with ledger._db() as conn:
                    lineage = [dict(r) for r in conn.execute("SELECT parent_run_id, child_run_id, relation FROM lineage").fetchall()]
                holdout_map = {}
                for r in runs:
                    h = ledger.get_holdout(r["run_id"])
                    if h:
                        holdout_map[r["run_id"]] = {k: h[k] for k in ("score_mean", "score_std", "score_worst", "success_rate", "timeout_rate", "failure_reasons")}
                manifest = mgr._load_manifest(exp_dir)
                self.send_json({
                    "summary": build_experiment_summary(mgr, jobs, exp_dir),
                    "manifest": manifest,
                    "runs": [_public_run(r, include_episodes=True) for r in runs],
                    "lineage": lineage,
                    "operator_holdout": holdout_map,
                    "jobs": jobs.jobs_for_experiment(real_id),
                    "champion_version": ledger.get_meta("champion_version", "v1"),
                    "git_log": repo._git("log", "--oneline", "-15", check=False),
                })
                return
            if parts[3] == "versions" and len(parts) >= 5:
                ref = parts[4]
                self.send_json(self._version_detail(exp_dir, ref))
                return
            if parts[3] == "compare" and len(parts) == 4:
                ra = (query.get("from") or ["v1"])[0]
                rb = (query.get("to") or ["latest"])[0]
                self.send_json(self._compare_detail(exp_dir, ra, rb))
                return
            if parts[3] == "files" and len(parts) == 4:
                ref = (query.get("ref") or ["champion"])[0]
                repo = PolicyRepo(exp_dir / "policy")
                from ..ledger import Ledger
                row = Ledger(exp_dir).resolve_run(ref)
                git_ref = row["git_commit"] if row and row.get("git_commit") else ref
                try:
                    commit = repo.resolve_commit(git_ref)
                except PolicyRepoError:
                    matched = row
                    if not matched:
                        raise
                    snap = Path(matched["run_dir"]) / "policy_snapshot"
                    self.send_json({"files": _list_snapshot_files(snap), "ref": ref})
                    return
                listing = subprocess.run(["git", "ls-tree", "-r", "--name-only", commit], cwd=str(repo.path), capture_output=True, text=True, check=True).stdout.splitlines()
                files = {}
                for rel in listing:
                    if "__pycache__" in rel or not rel.endswith((".py", ".yaml", ".md")):
                        continue
                    p = subprocess.run(["git", "show", f"{commit}:{rel}"], cwd=str(repo.path), capture_output=True, text=True)
                    if p.returncode == 0 and len(p.stdout) < 65536:
                        files[rel] = p.stdout
                self.send_json({"files": files, "commit": commit, "ref": ref})
                return

        # Explicit route parsing for nested run resources
        if path.startswith("/api/experiments/"):
            self._handle_experiment_subresource(path, query)
            return
        raise KeyError(f"Route not found: {path}")

    def _handle_experiment_subresource(self, path: str, query: dict[str, list[str]]) -> None:
        parts = [unquote(p) for p in path.split("/") if p]
        # parts: ['api', 'experiments', id, ...]
        exp_dir = self._exp_dir(parts[2])
        from ..ledger import Ledger
        ledger = Ledger(exp_dir)
        if len(parts) == 4:
            self.send_json(build_experiment_summary(self._srv.manager, self._srv.jobs, exp_dir))
            return
        if parts[3] == "runs" and len(parts) >= 6:
            run_id = parts[4]
            row = ledger.get_run(run_id)
            if not row:
                raise KeyError(f"Run {run_id} not found")
            run_dir = Path(row["run_dir"]).resolve()
            if parts[5] == "episodes" and len(parts) == 8:
                seed = int(parts[6]) if parts[6].isdigit() or (parts[6].startswith("-") and parts[6][1:].isdigit()) else None
                if seed is None or parts[7] not in ("trajectory", "final.png"):
                    raise ValueError("Invalid episode resource path")
                raw = run_dir / "raw" / f"seed_{seed}"
                if parts[7] == "trajectory":
                    f = (raw / "trajectory.json").resolve()
                    if raw.resolve() not in f.parents or f.is_symlink() or not f.exists():
                        raise FileNotFoundError(f"Trajectory unavailable for seed {seed} (episode may have timed out before writing trajectory)")
                    if f.stat().st_size > 32 * 1024 * 1024:
                        raise ValueError("Trajectory too large")
                    self.send_bytes(f.read_bytes(), "application/json; charset=utf-8")
                    return
                png = (raw / "final.png").resolve()
                if raw.resolve() not in png.parents or png.is_symlink() or not png.exists():
                    raise FileNotFoundError(f"Final frame PNG unavailable for seed {seed}")
                self.send_bytes(png.read_bytes(), "image/png")
                return
            if parts[5] == "logs" and len(parts) == 7:
                seed_str = parts[6]
                if not seed_str.lstrip("-").isdigit():
                    raise ValueError("Invalid seed")
                def tail(p: Path, limit: int = 16000) -> str:
                    if not p.exists() or p.is_symlink():
                        return ""
                    text = p.read_text(encoding="utf-8", errors="replace")
                    return text if len(text) <= limit else "...[trimmed]...\n" + text[-limit:]
                self.send_json({
                    "seed": int(seed_str),
                    "stdout": tail(run_dir / "logs" / f"seed_{seed_str}.log"),
                    "stderr": tail(run_dir / "logs" / f"seed_{seed_str}.stderr.log"),
                })
                return
            if parts[5] == "html" and len(parts) == 7:
                seed_str = parts[6]
                f = (run_dir / "replays" / f"seed_{seed_str}.html").resolve()
                if (run_dir / "replays").resolve() not in f.parents or f.is_symlink() or not f.exists():
                    raise FileNotFoundError("HTML replay not found")
                self.send_bytes(f.read_bytes(), "text/html; charset=utf-8")
                return
        raise KeyError(f"Subresource not found: {path}")

    def _version_detail(self, exp_dir: Path, ref: str) -> dict[str, Any]:
        from ..ledger import Ledger
        ledger = Ledger(exp_dir)
        repo = PolicyRepo(exp_dir / "policy")
        row = ledger.resolve_run(ref)
        parent_row = ledger.get_run(row["parent_run_id"]) if row and row.get("parent_run_id") else None
        diff_text = ""
        diff_stat = ""
        if row:
            snap_dir = Path(row["run_dir"]) / "policy_snapshot"
            parent_snap = Path(parent_row["run_dir"]) / "policy_snapshot" if parent_row and parent_row.get("run_dir") else exp_dir / "nonexistent"
            try:
                ca = repo.resolve_commit(row["git_commit"])
                cb_ref = parent_row["git_commit"] if parent_row else None
                if cb_ref:
                    cb = repo.resolve_commit(cb_ref)
                    if ca != cb:
                        diff_text = repo.diff(cb, ca)
                        diff_stat = repo.diff_stat(cb, ca)
                else:
                    diff_text = "# 初始基线版本（无父代 diff）"
                    diff_stat = f"{len(_list_snapshot_files(snap_dir))} files"
            except Exception:
                diff_text = _snapshot_diff(parent_snap, snap_dir)
                diff_stat = f"snapshot diff ({len(diff_text.splitlines())} lines)"
            exp_json = {}
            p = Path(row["experiment_json"])
            if p.exists():
                exp_json = json.loads(p.read_text(encoding="utf-8"))
            files = _list_snapshot_files(snap_dir)
            result = _public_run(row, include_episodes=True)
            h = ledger.get_holdout(row["run_id"])
            holdout_summary = {k: h[k] for k in ("score_mean", "score_std", "score_worst", "success_rate", "timeout_rate", "failure_reasons")} if h else None
            return {
                "version": result,
                "experiment": {k: v for k, v in exp_json.items() if k != "episodes"},
                "parent": _summary_row(parent_row) if parent_row else None,
                "diff": diff_text[:200000],
                "diff_stat": diff_stat,
                "files": files,
                "holdout": holdout_summary,
            }
        # Resolve pure git ref (tag/commit) even without run row
        commit = repo.resolve_commit(ref)
        names = subprocess.run(["git", "ls-tree", "-r", "--name-only", commit], cwd=str(repo.path), capture_output=True, text=True).stdout.splitlines()
        files = {}
        for rel in names:
            if rel.endswith((".py", ".yaml")) and "__pycache__" not in rel:
                out = subprocess.run(["git", "show", f"{commit}:{rel}"], cwd=str(repo.path), capture_output=True, text=True)
                if out.returncode == 0:
                    files[rel] = out.stdout
        return {"version": None, "commit": commit, "files": files, "diff": "", "experiment": {}}

    def _compare_detail(self, exp_dir: Path, ra: str, rb: str) -> dict[str, Any]:
        from ..ledger import Ledger
        mgr, jobs = self._srv.manager, self._srv.jobs
        cmp_res = mgr.compare(str(exp_dir), ra, rb)
        ledger = Ledger(exp_dir)
        row_a, row_b = ledger.resolve_run(ra), ledger.resolve_run(rb)
        eps_a = {}
        eps_b = {}
        for row, target in ((row_a, eps_a), (row_b, eps_b)):
            p = Path(row["experiment_json"]) if row else None
            if p and p.exists():
                for ep in json.loads(p.read_text(encoding="utf-8")).get("episodes", []):
                    target[ep["seed"]] = ep
        per_seed = []
        for seed in sorted(set(eps_a) | set(eps_b)):
            ea, eb = eps_a.get(seed), eps_b.get(seed)
            sa = ea.get("score") if ea else None
            sb = eb.get("score") if eb else None
            per_seed.append({
                "seed": seed, "score_a": sa, "score_b": sb,
                "delta": (sb - sa) if (sa is not None and sb is not None) else None,
                "reason_a": ea.get("termination_reason") if ea else None,
                "reason_b": eb.get("termination_reason") if eb else None,
                "steps_a": ea.get("steps") if ea else None,
                "steps_b": eb.get("steps") if eb else None,
            })
        cmp_res["per_seed"] = per_seed
        cmp_res["experiment_id"] = exp_dir.name
        return cmp_res

    def _serve_sse(self) -> None:
        jobs = self._srv.jobs
        self.send_response(200)
        self.send_header("Content-Type", "text/event-stream; charset=utf-8")
        self.send_header("Cache-Control", "no-cache")
        self.send_header("Connection", "keep-alive")
        self.send_header("X-Accel-Buffering", "no")
        self._cors()
        self.end_headers()
        q = jobs.subscribe(maxsize=500)
        try:
            self.wfile.write(b": connected\n\n")
            self.wfile.flush()
            while not self._srv._stopping.is_set():
                try:
                    msg = q.get(timeout=10)
                except Exception:
                    self.wfile.write(b": heartbeat\n\n")
                    self.wfile.flush()
                    continue
                if msg.get("type") == "shutdown":
                    break
                data = json.dumps(msg, ensure_ascii=False, default=str)
                self.wfile.write(f"data: {data}\n\n".encode("utf-8"))
                self.wfile.flush()
        except (BrokenPipeError, ConnectionResetError, OSError):
            pass
        finally:
            jobs.unsubscribe(q)

    # ---------------- POST routes ----------------
    def _handle_api_post(self, path: str, body: dict[str, Any]) -> None:
        jobs = self._srv.jobs
        parts = [unquote(p) for p in path.split("/") if p]

        if path == "/api/experiments":
            self._post_create_experiment(body)
            return

        if parts[:2] == ["api", "jobs"] and len(parts) == 4:
            job_id = parts[2]
            action = parts[3]
            if action == "cancel":
                job = jobs.cancel(job_id)
                if not job:
                    raise KeyError(f"Job {job_id} not found")
                self.send_json(job)
                return
            if action == "resume":
                self.send_json(jobs.resume(job_id), status=202)
                return

        if parts[:2] == ["api", "experiments"] and len(parts) == 4:
            exp_dir = self._exp_dir(parts[2])
            action = parts[3]
            if action == "improve":
                params = self._validate_improve_params(body)
                job = jobs.submit("improve", body.get("label") or f"继续进化 · {exp_dir.name}", experiment_ref=str(exp_dir), params=params)
                self.send_json(job, status=202)
                return
            if action == "evaluate":
                split = body.get("split", "dev")
                if split not in ("dev", "smoke", "holdout", "audit"):
                    raise ValueError("split must be dev, smoke, holdout or audit")
                params = {
                    "ref": str(body.get("ref") or "latest"), "split": split,
                    "sandbox": body.get("sandbox"), "image": body.get("image"),
                }
                job = jobs.submit("evaluate", f"评估 {params['ref']} ({split})", experiment_ref=str(exp_dir), params=params)
                self.send_json(job, status=202)
                return
            if action == "rollback":
                if not body.get("confirm"):
                    raise ValueError("Manual rollback requires confirm=true")
                active = jobs.active_jobs_for_experiment(exp_dir.name)
                if any(j["status"] in ("running", "cancelling") for j in active):
                    raise RuntimeError("Experiment has a running job; cancel or wait for it before manual rollback")
                from ..ledger import Ledger
                ledger = Ledger(exp_dir)
                ref = str(body.get("ref") or "")
                row = ledger.resolve_run(ref)
                repo = PolicyRepo(exp_dir / "policy")
                git_ref = row["git_commit"] if row else ref
                commit = repo.resolve_commit(git_ref)
                repo._git("checkout", "-B", "champion", commit)
                repo._git("clean", "-fd")
                if row:
                    ledger.set_meta("best_run_id", row["run_id"])
                    tag = repo._git("describe", "--tags", "--exact-match", commit, check=False)
                    ledger.set_meta("champion_version", tag or row["policy_version"])
                ledger.append_event("manual_rollback", {"target_ref": ref, "commit": commit, "run_id": row["run_id"] if row else None})
                write_reports(exp_dir)
                self.send_json({"ok": True, "summary": build_experiment_summary(self._srv.manager, jobs, exp_dir)})
                return
        raise KeyError(f"Route not found: {path}")

    def _validate_improve_params(self, body: dict[str, Any]) -> dict[str, Any]:
        agent_kind = body.get("agent", "demo")
        if agent_kind not in ("demo", "command", "session", "api"):
            raise ValueError("agent must be demo, command, session or api")
        command = str(body.get("command") or "").strip()
        if agent_kind == "command" and not command:
            raise ValueError("command agent requires a non-empty --command command string")
        max_iterations = int(body.get("max_iterations", 3))
        branches = int(body.get("branches", 1))
        parent_strategy = body.get("parent_strategy", "best")
        if not (1 <= max_iterations <= 50):
            raise ValueError("max_iterations must be in 1..50")
        if not (1 <= branches <= 8):
            raise ValueError("branches must be in 1..8")
        if parent_strategy not in ("best", "score_child_prop", "random"):
            raise ValueError("Invalid parent_strategy")
        sandbox = body.get("sandbox")
        if sandbox is not None and sandbox not in ("local", "docker"):
            raise ValueError("sandbox must be local or docker")
        api_model = str(body.get("api_model") or "deepseek-chat").strip()
        if len(api_model) > 100:
            raise ValueError("api_model too long")
        constraints = body.get("constraints")
        if constraints is not None and (not isinstance(constraints, dict) or len(constraints) > 30):
            raise ValueError("constraints must be a JSON object with <= 30 entries")
        return {
            "agent": agent_kind,
            "api_key": body.get("api_key") or None,
            "api_model": api_model,
            "api_base_url": (str(body.get("api_base_url") or "").strip() or None),
            "api_key_env": (str(body.get("api_key_env") or "OPENAI_API_KEY").strip()),
            "api_temperature": float(body.get("api_temperature", 0.4)),
            "api_timeout_sec": float(body.get("api_timeout_sec", 300.0)),
            "max_test_repairs": max(0, min(3, int(body.get("max_test_repairs", 1)))),
            "constraints": constraints,
            "session_dir": body.get("session_dir"),
            "command": command,
            "agent_timeout_sec": float(body.get("agent_timeout_sec", 900.0)),
            "max_iterations": max_iterations,
            "branches": branches,
            "parent_strategy": parent_strategy,
            "smoke_seeds": max(0, int(body.get("smoke_seeds", 0))),
            "sandbox": sandbox,
            "image": body.get("image"),
        }

    def _post_create_experiment(self, body: dict[str, Any]) -> None:
        env_name = body.get("env", "breakout")
        if env_name == "mujoco_ant":
            env_name = "ant"
        if env_name not in ("breakout", "ant", "dispatch") and ":" not in env_name and not env_name.startswith("gym:"):
            raise ValueError("env must be 'breakout', 'ant', 'dispatch', 'gym:<EnvId>' or custom 'path/to/env.py:ClassName'")
        seeds = parse_seeds(body.get("seeds"), DEFAULT_DEV_SEEDS)
        disable_holdout = bool(body.get("disable_holdout", False))
        holdout_seeds = [] if disable_holdout else parse_seeds(body.get("holdout_seeds"), DEFAULT_HOLDOUT_SEEDS)
        audit_seeds = [] if disable_holdout else parse_seeds(body.get("audit_seeds"), DEFAULT_AUDIT_SEEDS)
        overlap = (set(seeds) & set(holdout_seeds)) or (set(seeds) & set(audit_seeds)) or (set(holdout_seeds) & set(audit_seeds))
        if overlap:
            raise ValueError(f"dev/holdout/audit seeds must be disjoint: overlap {sorted(overlap)}")

        policy_files = body.get("policy_files")
        if policy_files is not None:
            if not isinstance(policy_files, dict) or "policy.py" not in policy_files:
                raise ValueError("Custom policy requires a policy_files dict containing policy.py")
            for rel, content in policy_files.items():
                if not is_path_allowed(rel):
                    raise ValueError(f"Initial policy file path not allowed: {rel}")
                text = str(content)
                if len(text.encode("utf-8")) > 128 * 1024:
                    raise ValueError(f"Policy file too large: {rel}")
                if rel.endswith(".py"):
                    try:
                        compile(text, rel, "exec")
                    except SyntaxError as exc:
                        raise ValueError(f"Syntax error in {rel}: {exc}") from exc

        sandbox_backend = body.get("sandbox", "local")
        if sandbox_backend not in ("local", "docker"):
            raise ValueError("sandbox must be local or docker")
        sandbox_cfg = SandboxConfig(
            backend=sandbox_backend,
            image=body.get("image") or "python:3.12-slim",
            timeout_sec=float(body.get("timeout_sec", 60.0)),
        ).to_dict()

        max_iterations = int(body.get("max_iterations", 3))
        if not (0 <= max_iterations <= 50):
            raise ValueError("max_iterations for new experiment must be in 0..50")

        create_params = {
            "env": env_name,
            "seeds": seeds,
            "holdout_seeds": holdout_seeds,
            "audit_seeds": audit_seeds,
            "name": body.get("name"),
            "max_steps": body.get("max_steps"),
            "min_mean_delta": body.get("min_mean_delta"),
            "std_penalty": float(body.get("std_penalty", 0.0)),
            "max_worst_regression": body.get("max_worst_regression"),
            "max_holdout_regression": body.get("max_holdout_regression"),
            "disable_holdout": disable_holdout,
            "max_env_steps": int(body.get("max_env_steps", 10_000_000)),
            "max_api_cost_usd": body.get("max_api_cost_usd"),
            "max_workers": int(body.get("max_workers", 4)),
            "sandbox_config": sandbox_cfg,
            "constraints": body.get("constraints") or {},
            "task_spec": body.get("task_spec"),
        }
        improve_params = self._validate_improve_params({**body, "max_iterations": max(1, max_iterations)}) if max_iterations > 0 else {}
        improve_params.pop("sandbox", None)
        improve_params.pop("image", None)
        improve_params["constraints"] = body.get("constraints")

        params = {"create": create_params, "sandbox": sandbox_backend, "image": body.get("image"), **improve_params}
        if policy_files is not None:
            params["policy_files"] = {k: str(v) for k, v in policy_files.items()}

        kind = "create_and_evolve" if max_iterations > 0 else "create"
        label = f"{body.get('name') or '新实验'}（{max_iterations} 轮进化）" if max_iterations > 0 else f"{body.get('name') or '新实验'}（仅基线）"
        job = self._srv.jobs.submit(kind, label, params=params)
        self.send_json(job, status=202)

    # ---------------- static SPA ----------------
    def _serve_static(self, path: str) -> None:
        root = self._srv.web_static_dir
        index = root / "index.html"
        rel = unquote(path).lstrip("/")
        target = (root / rel).resolve() if rel else index
        if not target.is_relative_to(root):
            self.send_json({"error": "Forbidden"}, status=403)
            return
        if target.is_file():
            ctype = _MIME_OVERRIDES.get(target.suffix.lower()) or mimetypes.guess_type(str(target))[0] or "application/octet-stream"
            if ctype.startswith("text/") or ctype in ("application/json",):
                ctype += "; charset=utf-8" if "charset" not in ctype else ""
            cache = "public, max-age=31536000, immutable" if rel.startswith("assets/") else "no-cache"
            self.send_bytes(target.read_bytes(), ctype, cache=cache)
            return
        if index.exists() and ("." not in rel.split("/")[-1] or rel == ""):
            self.send_bytes(index.read_bytes(), "text/html; charset=utf-8", cache="no-cache")
            return
        if index.exists():
            self.send_json({"error": f"Static asset not found: {rel}"}, status=404)
        else:
            self.send_json({"error": "Web console static assets not built. Run: cd web && npm install && npm run build", "api_ok": True}, status=503)
