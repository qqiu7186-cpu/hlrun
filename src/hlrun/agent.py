"""AgentClient abstraction, headless CLI adapter, and offline DemoAgent."""

from __future__ import annotations

import json
import os
import re
import shlex
import signal
import subprocess
import threading
import time
from abc import ABC, abstractmethod
from dataclasses import asdict, dataclass, field
from pathlib import Path
from typing import Any

VALID_CHANGE_TYPES = {"structural", "scalar", "refactor", "probe"}


class NoMoreProposals(RuntimeError):
    """Raised by an AgentClient when it judges the search converged / out of ideas."""


class AgentCancelled(RuntimeError):
    """Raised when a running external agent command is cancelled by the operator."""


@dataclass
class StructuredChange:
    diagnosis: str
    hypothesis: str
    expected_metric: str = ""
    change_type: str = "structural"
    signature: str = ""
    changed_files: list[str] = field(default_factory=list)
    rollback_commit: str = ""
    cost_usd: float = 0.0
    agent_stdout_tail: str = ""

    def to_dict(self) -> dict[str, Any]:
        return asdict(self)

    @classmethod
    def from_dict(cls, data: dict[str, Any]) -> "StructuredChange":
        if not isinstance(data, dict):
            raise ValueError("proposal must be a JSON object")
        for key in ("diagnosis", "hypothesis"):
            if not isinstance(data.get(key), str) or not data[key].strip():
                raise ValueError(f"proposal requires non-empty string '{key}'")
            if len(data[key]) > 4000:
                raise ValueError(f"proposal field '{key}' exceeds 4000 chars")
        change_type = str(data.get("change_type", "structural")).strip().lower()
        if change_type not in VALID_CHANGE_TYPES:
            raise ValueError(f"change_type must be one of {sorted(VALID_CHANGE_TYPES)}, got {change_type!r}")
        changed_files = data.get("changed_files") or []
        if not isinstance(changed_files, list) or not all(isinstance(f, str) for f in changed_files):
            raise ValueError("changed_files must be a list of relative paths")
        signature = str(data.get("signature") or data["hypothesis"][:32]).strip()
        signature = re.sub(r"[^a-zA-Z0-9_\-]", "_", signature)[:64] or "proposal"
        cost = float(data.get("cost_usd") or 0.0)
        return cls(
            diagnosis=data["diagnosis"].strip(),
            hypothesis=data["hypothesis"].strip(),
            expected_metric=str(data.get("expected_metric", ""))[:1000],
            change_type=change_type,
            signature=signature,
            changed_files=changed_files,
            rollback_commit=str(data.get("rollback_commit", "")),
            cost_usd=max(0.0, cost),
            agent_stdout_tail=str(data.get("agent_stdout_tail", ""))[-4000:],
        )


class AgentClient(ABC):
    """Uniform interface over any coding agent (local CLI, API wrapper, or demo)."""

    @abstractmethod
    def propose(self, evidence: dict[str, Any], repo_path: Path, branch_index: int = 0) -> StructuredChange:
        """Edit files inside `repo_path` and return a structured proposal."""


def extract_json_object(text: str) -> dict[str, Any]:
    """Extract the last proposal-like JSON object from free-form agent output."""
    # 1) Last fenced ```json ...``` block with a dict.
    fenced = re.findall(r"```(?:json)?\s*(\{.*?\})\s*```", text, flags=re.DOTALL)
    for blob in reversed(fenced):
        try:
            obj = json.loads(blob)
            if isinstance(obj, dict) and ("diagnosis" in obj or "hypothesis" in obj):
                return obj
        except json.JSONDecodeError:
            continue

    # 2) Direct JSON parse (whole stdout is a JSON object).
    stripped = text.strip()
    try:
        obj = json.loads(stripped)
        if isinstance(obj, dict):
            # Support `claude -p --output-format json` envelopes.
            if isinstance(obj.get("result"), str):
                try:
                    inner = extract_json_object(obj["result"])
                    if "cost_usd" not in inner and obj.get("total_cost_usd"):
                        inner["cost_usd"] = float(obj["total_cost_usd"])
                    return inner
                except ValueError:
                    pass
            if "diagnosis" in obj or "hypothesis" in obj:
                return obj
    except json.JSONDecodeError:
        pass

    # 3) Scan all balanced JSON objects and pick the last proposal-shaped one.
    decoder = json.JSONDecoder()
    found = []
    for idx, ch in enumerate(text):
        if ch != "{":
            continue
        try:
            obj, _ = decoder.raw_decode(text[idx:])
            if isinstance(obj, dict) and ("diagnosis" in obj or "hypothesis" in obj):
                found.append(obj)
        except json.JSONDecodeError:
            continue
    if found:
        return found[-1]
    raise ValueError("Could not find a JSON proposal with 'diagnosis' and 'hypothesis' in agent output")


def build_agent_prompt(evidence: dict[str, Any], branch_index: int = 0, total_branches: int = 1) -> str:
    compact = json.dumps(evidence, ensure_ascii=False, separators=(",", ":"))
    branch_note = (
        f"You are exploring branch {branch_index + 1} of {total_branches} competing hypotheses. "
        f"Pick a genuinely distinct mechanism for branch {branch_index + 1} if branch_index > 0.\n"
        if total_branches > 1
        else ""
    )
    return f"""You are the Coding Agent for an open-source Heuristic Learning (HL) platform.
Your job is to improve a Heuristic System (code, not neural weights) in the current Git repository.
{branch_note}
Hard rules:
1. Edit files directly in the current working directory. Do NOT create a git commit or tag yourself.
2. Only modify allowed files listed in evidence. Never touch environment physics, scoring, max_steps, or tests outside the repo.
3. Policy code receives ONLY `observation` in memory and returns an integer in {{-1, 0, 1}}. `reset()` takes no arguments and is never given the environment seed.
4. Policy modules must pass a static source audit: NO imports of os/subprocess/socket/ctypes/urllib/pathlib/shutil/etc., NO open()/eval()/exec() calls.
5. Do not memorize seeds or hardcode per-episode trajectories. Add a regression test in tests/ for the failure you target. Maintain `memory.md` (cross-round HS memory). Use `change_type: "probe"` with a script in `tests/probe_<name>.py` when you need environment measurements before editing policy code.
6. Run `python3 -m unittest discover -s tests -v` yourself if helpful before finishing.
7. After editing files, output ONE JSON object (preferably in a ```json fenced block) with EXACTLY these fields:
{{
  "diagnosis": "...",
  "hypothesis": "...",
  "change_type": "structural" | "scalar" | "refactor" | "probe",
  "signature": "short_snake_case_identifier",
  "changed_files": ["relative/path.py", "tests/test_x.py"],
  "expected_metric": "..."
}}

Evidence pack (bounded; holdout/audit seeds and scores are intentionally withheld):
{compact}
"""


class CommandAgentClient(AgentClient):
    """Adapter for any headless coding-agent CLI.

    Examples:
      CommandAgentClient("claude -p")                      # prompt on stdin
      CommandAgentClient("claude -p --output-format json")  # JSON envelope supported
      CommandAgentClient("codex exec --full-auto -")        # prompt on stdin
      CommandAgentClient("python my_agent.py {prompt_file}")# explicit prompt path
    """

    def __init__(self, command: str | list[str], timeout_sec: float = 900.0, artifact_dir: str | Path | None = None):
        self.command = command
        self.timeout_sec = float(timeout_sec)
        self.artifact_dir = Path(artifact_dir) if artifact_dir else None
        self.last_trace: dict[str, Any] = {}
        self.cancel_event = None

    def propose(self, evidence: dict[str, Any], repo_path: Path, branch_index: int = 0) -> StructuredChange:
        prompt = build_agent_prompt(evidence, branch_index=branch_index)
        art_dir = self.artifact_dir or (Path(repo_path).parent / "agent_traces")
        art_dir.mkdir(parents=True, exist_ok=True)
        prompt_file = art_dir / "agent_prompt.md"
        prompt_file.write_text(prompt, encoding="utf-8")

        cmd: str | list[str]
        use_shell = isinstance(self.command, str)
        if isinstance(self.command, str) and ("{prompt_file}" in self.command or "{repo}" in self.command):
            cmd = self.command.format(prompt_file=shlex.quote(str(prompt_file)), repo=shlex.quote(str(repo_path)))
        elif isinstance(self.command, list):
            cmd = [part.format(prompt_file=str(prompt_file), repo=str(repo_path)) for part in self.command]
        else:
            cmd = self.command

        start = time.monotonic()
        use_input = not ("{prompt_file}" in str(self.command) and use_shell)
        proc = subprocess.Popen(
            cmd,
            shell=use_shell,
            cwd=str(repo_path),
            stdin=subprocess.PIPE if use_input else subprocess.DEVNULL,
            stdout=subprocess.PIPE,
            stderr=subprocess.PIPE,
            text=True,
            encoding="utf-8",
            start_new_session=True,
        )
        comm_result: dict[str, tuple[str, str]] = {}

        def _comm():
            try:
                comm_result["out"] = proc.communicate(input=prompt if use_input else None)
            except Exception as exc:  # pragma: no cover
                comm_result["error"] = (str(exc), "")  # type: ignore

        t = threading.Thread(target=_comm, daemon=True)
        t.start()
        deadline = start + self.timeout_sec
        cancelled = False
        while t.is_alive():
            t.join(timeout=0.2)
            if self.cancel_event is not None and self.cancel_event.is_set():
                cancelled = True
                break
            if time.monotonic() > deadline:
                break
        if cancelled or t.is_alive():
            try:
                os.killpg(proc.pid, signal.SIGKILL)
            except (ProcessLookupError, PermissionError):
                proc.kill()
            t.join(timeout=5)
            (art_dir / "agent_stderr.txt").write_text("cancelled by operator" if cancelled else "timeout", encoding="utf-8")
            if cancelled:
                raise AgentCancelled("Agent command cancelled by operator")
            raise TimeoutError(f"Agent command exceeded {self.timeout_sec}s timeout")
        out, err = comm_result.get("out", ("", ""))
        rc = proc.returncode if proc.returncode is not None else 1

        duration = round(time.monotonic() - start, 3)
        (art_dir / "agent_stdout.txt").write_text(out or "", encoding="utf-8")
        (art_dir / "agent_stderr.txt").write_text(err or "", encoding="utf-8")
        self.last_trace = {"duration_sec": duration, "returncode": rc, "artifact_dir": str(art_dir)}
        if rc != 0 and not (out and out.strip().startswith("{")):
            raise RuntimeError(f"Agent command exited {rc}: {(err or out)[-800:]}")

        raw = extract_json_object(out or "")
        if "cost_usd" not in raw:
            match = re.search(r'"total_cost_usd"\s*:\s*([0-9.]+)', out or "")
            if match:
                raw["cost_usd"] = float(match.group(1))
        raw["agent_stdout_tail"] = (out or "")[-3000:]
        return StructuredChange.from_dict(raw)


# ---------------------------------------------------------------------------
# Deterministic offline DemoAgent (no LLM/API key required)
# ---------------------------------------------------------------------------

_HELPER_PREDICT = '''def predict_landing_x(ball_x, ball_y, ball_vx, ball_vy, paddle_y=278.0, width=400.0, radius=5.0):
    """Predict horizontal intercept at paddle height with perfect wall reflections."""
    if ball_vy <= 1e-6:
        return ball_x
    t = (paddle_y - ball_y) / ball_vy
    if t < 0 or t > 600:
        return ball_x
    projected = ball_x + ball_vx * t
    span = width - 2 * radius
    m = (projected - radius) % (2 * span)
    return radius + (m if m <= span else 2 * span - m)
'''

_STAGE1_CONTROLLER = '''"""Bounce-aware controller: blend current ball position with predicted wall-reflected intercept."""

''' + _HELPER_PREDICT + '''

class BounceBlendController:
    def __init__(self, config: dict):
        self.deadband = float(config.get("deadband", 4.0))
        self.alpha = float(config.get("blend_alpha", 0.7))
        self.near_y = float(config.get("prediction_max_y", 235.0))
        self.mode = str(config.get("controller_mode", "bounce_blend"))
        self.tunnel_offset = float(config.get("tunnel_offset", 38.0))

    def reset(self) -> None:
        pass

    def target_x(self, state: dict) -> float:
        bx = state["ball_x"]
        if self.mode == "tunnel_bias":
            return bx + (self.tunnel_offset if bx < 200 else -self.tunnel_offset)
        if self.mode == "pure_landing":
            return predict_landing_x(bx, state["ball_y"], state["ball_vx"], state["ball_vy"])
        if state["ball_vy"] > 0 and state["ball_y"] < self.near_y:
            landing = predict_landing_x(bx, state["ball_y"], state["ball_vx"], state["ball_vy"])
            return (1.0 - self.alpha) * bx + self.alpha * landing
        return bx

    def act(self, state: dict) -> int:
        error = self.target_x(state) - state["paddle_center"]
        if error > self.deadband:
            return 1
        if error < -self.deadband:
            return -1
        return 0


def build_controller(config: dict):
    return BounceBlendController(config)
'''

_STAGE3_CONTROLLER = '''"""Refactored predictive controller with parameters centralized in config.yaml."""

''' + _HELPER_PREDICT + '''

class PredictiveController:
    def __init__(self, cfg: dict):
        self.db = float(cfg.get("deadband", 4.0))
        self.alpha = float(cfg.get("blend_alpha", 0.7))
        self.max_y = float(cfg.get("prediction_max_y", 235.0))

    def reset(self) -> None:
        pass

    def act(self, s: dict) -> int:
        bx, vy = s["ball_x"], s["ball_vy"]
        use_pred = vy > 0 and s["ball_y"] < self.max_y
        land = predict_landing_x(bx, s["ball_y"], s["ball_vx"], vy) if use_pred else bx
        target = (1.0 - self.alpha) * bx + self.alpha * land if use_pred else bx
        diff = target - s["paddle_center"]
        return 1 if diff > self.db else (-1 if diff < -self.db else 0)


def build_controller(config: dict):
    return PredictiveController(config)
'''

_STAGE1_TEST = '''import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from controller import predict_landing_x  # noqa: E402


class BouncePredictionTest(unittest.TestCase):
    def test_straight_drop_lands_at_wall_boundary(self):
        # Ball moving right-down toward right wall x=400: reaches x+r first if no wall bounce,
        # or after wall bounce reflects back left.
        x = predict_landing_x(390, 200, 6, 4, paddle_y=278, width=400, radius=5)
        self.assertTrue(5 <= x <= 395)
        # Symmetry with respect to horizontal velocity sign from mid-court.
        xr = predict_landing_x(200, 150, 4, 4)
        xl = predict_landing_x(200, 150, -4, 4)
        self.assertAlmostEqual(xr + xl, 400.0)

    def test_upward_ball_returns_current_x(self):
        self.assertEqual(predict_landing_x(123, 100, 3, -4), 123)


if __name__ == "__main__":
    unittest.main()
'''


class DemoAgent(AgentClient):
    """Offline deterministic agent that demonstrates the full HL loop:

    - Iteration 1: proposes bounce-blend prediction (+ unit test). Parallel branch_index
      1 proposes pure landing prediction, branch_index 2 proposes scalar-only tuning.
    - Next iteration: proposes a plausible-looking but over-biased tunnel-chasing rule
      (`signature='aggressive_tunnel_bias'`) that overfits corridor chasing and regresses.
      The platform gate rejects and rolls it back, recording a dead end.
    - Following iteration: sees the dead end, skips that family, and performs a behavior-
      preserving refactor moving magic numbers into config.yaml and reducing code sprawl.
    """

    def propose(self, evidence: dict[str, Any], repo_path: Path, branch_index: int = 0) -> StructuredChange:
        env_name = (evidence.get("environment") or {}).get("name", "breakout")
        if env_name == "ant":
            from .ant_agent import AntDemoAgent

            return AntDemoAgent().propose(evidence, repo_path, branch_index=branch_index)
        controller_path = repo_path / "controller.py"
        config_path = repo_path / "config.yaml"
        controller = controller_path.read_text(encoding="utf-8")

        if "predict_landing_x" not in controller:
            if branch_index == 1:
                cfg = config_path.read_text(encoding="utf-8").replace("controller_mode: track", "controller_mode: pure_landing")
                cfg = cfg.replace("deadband: 3.0", "deadband: 5.0")
                config_path.write_text(cfg, encoding="utf-8")
                controller_path.write_text(_STAGE1_CONTROLLER, encoding="utf-8")
                (repo_path / "tests" / "test_bounce_prediction.py").write_text(_STAGE1_TEST, encoding="utf-8")
                return StructuredChange(
                    diagnosis="Pure position chasing reacts late after wall bounces; pure landing mode tests full intercept targeting.",
                    hypothesis="Targeting the wall-reflected landing point directly reduces late reactions compared to current-x chasing.",
                    change_type="structural",
                    signature="pure_landing_branch",
                    changed_files=["controller.py", "config.yaml", "tests/test_bounce_prediction.py"],
                    expected_metric="Compare missed_ball and score_mean against branch A on identical dev seeds",
                )
            if branch_index == 2:
                cfg = config_path.read_text(encoding="utf-8").replace("deadband: 3.0", "deadband: 8.0")
                config_path.write_text(cfg, encoding="utf-8")
                return StructuredChange(
                    diagnosis="Baseline jitter causes paddle overshoot; only scalar deadband is tuned without structural edits.",
                    hypothesis="A wider scalar deadband (3 -> 8) reduces unnecessary reversals while preserving position tracking.",
                    change_type="scalar",
                    signature="scalar_deadband_branch",
                    changed_files=["config.yaml"],
                    expected_metric="Measure whether scalar tuning matches or trails structural prediction",
                )
            cfg = config_path.read_text(encoding="utf-8").replace("controller_mode: track", "controller_mode: bounce_blend")
            cfg = cfg.replace("deadband: 3.0", "deadband: 4.0")
            if "blend_alpha" not in cfg:
                cfg += "blend_alpha: 0.7\nprediction_max_y: 235.0\n"
            config_path.write_text(cfg, encoding="utf-8")
            controller_path.write_text(_STAGE1_CONTROLLER, encoding="utf-8")
            (repo_path / "tests" / "test_bounce_prediction.py").write_text(_STAGE1_TEST, encoding="utf-8")
            return StructuredChange(
                diagnosis="Baseline chases only the ball's current x; wall rebounds make the paddle arrive late (missed_ball is the leading failure).",
                hypothesis="Blending predicted wall-reflected landing x (weight 0.7) with current x while the ball is high moves the paddle earlier and cuts missed_ball.",
                change_type="structural",
                signature="bounce_blend_alpha07",
                changed_files=["controller.py", "config.yaml", "tests/test_bounce_prediction.py"],
                expected_metric="missed_ball share drops and dev score_mean rises above baseline without higher timeout_rate",
            )

        dead_sigs = {d.get("signature") for d in evidence.get("dead_ends_do_not_repeat", [])}
        if "aggressive_tunnel_bias" not in dead_sigs:
            # Deliberately over-biased structural edit: tests pass (valid actions) but score collapses.
            cfg = config_path.read_text(encoding="utf-8")
            cfg = cfg.replace("controller_mode: bounce_blend", "controller_mode: tunnel_bias")
            if "tunnel_offset:" not in cfg:
                cfg += "tunnel_offset: 38.0\n"
            config_path.write_text(cfg, encoding="utf-8")
            return StructuredChange(
                diagnosis="Remaining timeouts suggest the ball stays too long near center; biasing the paddle toward side corridors may push it into brick tunnels.",
                hypothesis="A fixed +-38px tunnel bias toward walls will channel the ball into side brick columns and clear bricks faster.",
                change_type="structural",
                signature="aggressive_tunnel_bias",
                changed_files=["config.yaml"],
                expected_metric="Hypothesized higher brick clears, but risky fixed offset near walls",
            )

        if "PredictiveController" in controller:
            raise NoMoreProposals("DemoAgent exhausted its built-in curriculum; predictive controller is already simplified.")
        # Behavior-preserving simplification after trying the dead end.
        controller_path.write_text(_STAGE3_CONTROLLER, encoding="utf-8")
        return StructuredChange(
            diagnosis="The aggressive tunnel-bias branch failed gates and is in dead-end memory. Current predictive controller carries unused tunnel mode branches and hardcoded defaults.",
            hypothesis="Removing the unused tunnel branch and consolidating target computation preserves predictive behavior while lowering cyclomatic complexity and LOC.",
            change_type="refactor",
            signature="simplify_predictive_controller",
            changed_files=["controller.py"],
            expected_metric="Equal score_mean on dev seeds with lower complexity_score",
        )
