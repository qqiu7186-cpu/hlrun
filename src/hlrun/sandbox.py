from __future__ import annotations

import json
import os
import resource
import shutil
import signal
import subprocess
import sys
import time
import uuid
from dataclasses import asdict, dataclass
from pathlib import Path

SRC_ROOT = Path(__file__).resolve().parents[1]


@dataclass
class SandboxConfig:
    backend: str = "local"  # local | docker
    image: str = "python:3.12-slim"
    python_bin: str = "python"
    python_executable: str = ""  # optional override for local subprocess python (e.g. .venv-3d/bin/python)
    timeout_sec: float = 30.0
    test_timeout_sec: float = 20.0
    cpu_time_sec: int = 25
    memory_mb: int = 512
    cpus: float = 1.0
    pids_limit: int = 64

    def to_dict(self) -> dict:
        return asdict(self)


@dataclass
class CommandOutcome:
    returncode: int
    timed_out: bool
    duration_sec: float
    stdout_path: str
    stderr_path: str
    backend: str
    network_isolated: bool
    cancelled: bool = False


def env_plugin_mounts(env_name: str) -> list[str]:
    if ":" not in env_name:
        return []
    file_part = env_name.rsplit(":", 1)[0]
    p = Path(file_part)
    if p.is_file():
        rp = p.resolve()
        return ["-v", f"{rp}:{rp}:ro"]
    return []

class SandboxExecutor:
    """Runs untrusted policy code either in local subprocesses or locked-down Docker containers."""

    def __init__(self, config: SandboxConfig | None = None, cancel_event=None):
        self.config = config or SandboxConfig()
        self.cancel_event = cancel_event

    def _set_limits(self) -> None:
        cfg = self.config
        for limit, value in (
            (resource.RLIMIT_CPU, (cfg.cpu_time_sec, cfg.cpu_time_sec + 2)),
            (resource.RLIMIT_AS, (cfg.memory_mb * 1024 * 1024, cfg.memory_mb * 1024 * 1024)),
            (resource.RLIMIT_FSIZE, (32 * 1024 * 1024, 32 * 1024 * 1024)),
            (resource.RLIMIT_NOFILE, (128, 128)),
        ):
            try:
                resource.setrlimit(limit, value)
            except (ValueError, OSError):
                pass

    def _popen_local(self, command: list[str], cwd: Path, stdout, stderr) -> subprocess.Popen:
        env = {
            "PATH": os.environ.get("PATH", "/usr/bin:/bin"),
            "HOME": str(cwd),
            "LANG": "C.UTF-8",
            "LC_ALL": "C.UTF-8",
            "PYTHONIOENCODING": "utf-8",
            "PYTHONHASHSEED": "0",
        }
        return subprocess.Popen(
            command,
            cwd=str(cwd),
            env=env,
            stdin=subprocess.DEVNULL,
            stdout=stdout,
            stderr=stderr,
            start_new_session=True,
            preexec_fn=self._set_limits if os.name == "posix" else None,
        )

    def _execute(
        self,
        command: list[str],
        cwd: Path,
        stdout_path: Path,
        stderr_path: Path,
        timeout_sec: float,
        docker_container_name: str | None = None,
    ) -> CommandOutcome:
        stdout_path.parent.mkdir(parents=True, exist_ok=True)
        stderr_path.parent.mkdir(parents=True, exist_ok=True)
        start = time.monotonic()
        timed_out = False
        cancelled = False
        with stdout_path.open("w", encoding="utf-8") as out_f, stderr_path.open("w", encoding="utf-8") as err_f:
            if self.config.backend == "docker" and docker_container_name:
                proc = subprocess.Popen(
                    command,
                    cwd=str(cwd),
                    stdin=subprocess.DEVNULL,
                    stdout=out_f,
                    stderr=err_f,
                    start_new_session=True,
                )
            else:
                proc = self._popen_local(command, cwd, out_f, err_f)
            deadline = start + timeout_sec
            rc: int | None = None
            while True:
                if self.cancel_event is not None and self.cancel_event.is_set():
                    cancelled = True
                    break
                remaining = deadline - time.monotonic()
                if remaining <= 0:
                    timed_out = True
                    break
                try:
                    rc = proc.wait(timeout=min(0.2, remaining))
                    break
                except subprocess.TimeoutExpired:
                    continue
            if timed_out or cancelled:
                try:
                    os.killpg(proc.pid, signal.SIGKILL)
                except (ProcessLookupError, PermissionError):
                    proc.kill()
                proc.wait(timeout=5)
            rc = proc.returncode if proc.returncode is not None else (rc if rc is not None else -9)
            # RLIMIT_CPU soft limit delivers SIGXCPU: CPU-time limit exceeded is a timeout.
            sigxcpu = getattr(signal, "SIGXCPU", 24)
            if not timed_out and rc in (-sigxcpu, 128 + sigxcpu):
                timed_out = True
            if (timed_out or cancelled) and docker_container_name:
                subprocess.run(
                    ["docker", "rm", "-f", docker_container_name],
                    stdout=subprocess.DEVNULL,
                    stderr=subprocess.DEVNULL,
                    timeout=15,
                )
        return CommandOutcome(
            returncode=rc,
            timed_out=timed_out,
            duration_sec=round(time.monotonic() - start, 4),
            stdout_path=str(stdout_path),
            stderr_path=str(stderr_path),
            backend=self.config.backend,
            network_isolated=self.config.backend == "docker",
            cancelled=cancelled,
        )

    def _docker_base(self, name: str, policy_snapshot: Path, extra_mounts: list[str] | None = None) -> list[str]:
        cfg = self.config
        cmd = [
            "docker", "run", "--rm", "--name", name,
            "--entrypoint", cfg.python_bin,
            "--network", "none",
            "--read-only",
            "--cap-drop", "ALL",
            "--security-opt", "no-new-privileges",
            "--pids-limit", str(cfg.pids_limit),
            "--memory", f"{cfg.memory_mb}m",
            "--cpus", str(cfg.cpus),
            "--tmpfs", "/tmp:rw,noexec,nosuid,size=64m",
            "-v", f"{policy_snapshot.resolve()}:/policy:ro",
        ]
        if extra_mounts:
            cmd.extend(extra_mounts)
        return cmd

    def run_episode(
        self,
        policy_snapshot: Path,
        seed: int,
        output_dir: Path,
        log_dir: Path,
        env_name: str = "breakout",
        max_steps: int | None = None,
        domain_shift: bool = False,
        env_options: dict | None = None,
    ) -> CommandOutcome:
        output_dir.mkdir(parents=True, exist_ok=True)
        cfg = self.config
        if cfg.backend == "docker":
            name = f"hlrun-ep-{os.getpid()}-{uuid.uuid4().hex[:10]}"
            cmd = self._docker_base(
                name,
                policy_snapshot,
                extra_mounts=[
                    "-v", f"{SRC_ROOT}:/opt/hl_src:ro",
                    "-v", f"{output_dir.resolve()}:/out:rw",
                    "-w", "/tmp",
                ] + env_plugin_mounts(env_name),
            ) + [
                cfg.image, "-I", "-B", "/opt/hl_src/hlrun/worker.py",
                "--src-root", "/opt/hl_src",
                "--policy-dir", "/policy",
                "--env", env_name,
                "--seed", str(seed),
                "--output-dir", "/out",
            ]
            if max_steps is not None:
                cmd += ["--max-steps", str(max_steps)]
            if domain_shift:
                cmd.append("--domain-shift")
            if env_options:
                cmd += ["--env-options", json.dumps(env_options, ensure_ascii=False)]
            return self._execute(
                cmd,
                Path.cwd(),
                log_dir / f"seed_{seed}.log",
                log_dir / f"seed_{seed}.stderr.log",
                cfg.timeout_sec,
                docker_container_name=name,
            )
        if cfg.backend != "local":
            raise ValueError(f"Unsupported sandbox backend: {cfg.backend}")

        private_policy = output_dir / "policy_snapshot"
        if private_policy.exists():
            shutil.rmtree(private_policy)
        shutil.copytree(
            policy_snapshot,
            private_policy,
            ignore=shutil.ignore_patterns(".git", "__pycache__"),
        )
        cmd = [
            (cfg.python_executable or sys.executable), "-I", "-B", str(SRC_ROOT / "hlrun" / "worker.py"),
            "--src-root", str(SRC_ROOT),
            "--policy-dir", str(private_policy.resolve()),
            "--env", env_name,
            "--seed", str(seed),
            "--output-dir", str(output_dir.resolve()),
        ]
        if max_steps is not None:
            cmd += ["--max-steps", str(max_steps)]
        if domain_shift:
            cmd.append("--domain-shift")
        if env_options:
            cmd += ["--env-options", json.dumps(env_options, ensure_ascii=False)]
        return self._execute(
            cmd,
            private_policy.resolve(),
            log_dir / f"seed_{seed}.log",
            log_dir / f"seed_{seed}.stderr.log",
            cfg.timeout_sec,
        )

    def run_policy_tests(self, policy_snapshot: Path, work_dir: Path) -> CommandOutcome:
        if not (policy_snapshot / "tests").is_dir():
            work_dir.mkdir(parents=True, exist_ok=True)
            out_p = work_dir / "policy_tests.stdout.log"
            err_p = work_dir / "policy_tests.stderr.log"
            out_p.write_text("No tests/ directory in policy repository; skipped repo unit tests (platform contract checks still run).\n", encoding="utf-8")
            err_p.write_text("", encoding="utf-8")
            return CommandOutcome(0, False, 0.0, str(out_p), str(err_p), self.config.backend, self.config.backend == "docker")
        if self.config.backend == "docker":
            cfg = self.config
            name = f"hlrun-test-{os.getpid()}-{uuid.uuid4().hex[:10]}"
            cmd = self._docker_base(name, policy_snapshot, extra_mounts=["-w", "/policy"]) + [cfg.image, "-B", "-m", "unittest", "discover", "-s", "tests", "-v"]
            return self._execute(
                cmd,
                Path.cwd(),
                work_dir / "policy_tests.stdout.log",
                work_dir / "policy_tests.stderr.log",
                cfg.test_timeout_sec,
                docker_container_name=name,
            )
        return self._execute(
            [(self.config.python_executable or sys.executable), "-B", "-m", "unittest", "discover", "-s", "tests", "-v"],
            policy_snapshot,
            work_dir / "policy_tests.stdout.log",
            work_dir / "policy_tests.stderr.log",
            self.config.test_timeout_sec,
        )

    def run_probe_script(self, policy_snapshot: Path, script_rel: str, work_dir: Path, env_name: str = "breakout") -> CommandOutcome:
        work_dir.mkdir(parents=True, exist_ok=True)
        out_json = (work_dir / f"{Path(script_rel).stem}_result.json").resolve()
        if self.config.backend == "docker":
            cfg = self.config
            name = f"hlrun-probe-{os.getpid()}-{uuid.uuid4().hex[:10]}"
            cmd = self._docker_base(
                name, policy_snapshot,
                extra_mounts=["-v", f"{SRC_ROOT}:/opt/hl_src:ro", "-v", f"{work_dir.resolve()}:/probe_out:rw", "-w", "/tmp"] + env_plugin_mounts(env_name),
            ) + [
                cfg.image, "-I", "-B", "/opt/hl_src/hlrun/probe_runner.py",
                "--src-root", "/opt/hl_src", "--policy-dir", "/policy",
                "--env", env_name, "--script", script_rel, "--output", f"/probe_out/{Path(script_rel).stem}_result.json",
            ]
            return self._execute(
                cmd, Path.cwd(), work_dir / f"{Path(script_rel).stem}.stdout.log",
                work_dir / f"{Path(script_rel).stem}.stderr.log", min(90.0, self.config.timeout_sec),
                docker_container_name=name,
            )
        py = self.config.python_executable or sys.executable
        cmd = [
            py, "-B", str(SRC_ROOT / "hlrun" / "probe_runner.py"),
            "--src-root", str(SRC_ROOT), "--policy-dir", str(policy_snapshot.resolve()),
            "--env", env_name, "--script", script_rel, "--output", str(out_json),
        ]
        return self._execute(
            cmd, policy_snapshot.resolve(),
            work_dir / f"{Path(script_rel).stem}.stdout.log",
            work_dir / f"{Path(script_rel).stem}.stderr.log",
            min(90.0, self.config.timeout_sec),
        )

    def run_contract_checks(self, policy_snapshot: Path, work_dir: Path, env_name: str = "breakout", env_options: dict | None = None) -> CommandOutcome:
        if self.config.backend == "docker":
            cfg = self.config
            name = f"hlrun-contract-{os.getpid()}-{uuid.uuid4().hex[:10]}"
            cmd = self._docker_base(
                name,
                policy_snapshot,
                extra_mounts=["-v", f"{SRC_ROOT}:/opt/hl_src:ro", "-w", "/tmp"] + env_plugin_mounts(env_name),
            ) + [
                cfg.image, "-I", "-B", "/opt/hl_src/hlrun/contract_checks.py",
                "--src-root", "/opt/hl_src", "--policy-dir", "/policy", "--env", env_name,
            ] + (["--env-options", json.dumps(env_options, ensure_ascii=False)] if env_options else [])
        else:
            cmd = [
                (self.config.python_executable or sys.executable), "-I", "-B", str(SRC_ROOT / "hlrun" / "contract_checks.py"),
                "--src-root", str(SRC_ROOT), "--policy-dir", str(policy_snapshot.resolve()), "--env", env_name,
            ] + (["--env-options", json.dumps(env_options, ensure_ascii=False)] if env_options else [])
        return self._execute(
            cmd,
            Path.cwd(),
            work_dir / "contract.stdout.log",
            work_dir / "contract.stderr.log",
            self.config.test_timeout_sec,
            docker_container_name=name if self.config.backend == "docker" else None,
        )
