"""Isolated episode worker. Executed in a subprocess or Docker container."""

from __future__ import annotations

import argparse
import importlib.util
import json
import sys
import time
import traceback
from pathlib import Path


def load_policy(policy_dir: Path, config: dict):
    sys.path.insert(0, str(policy_dir))
    spec = importlib.util.spec_from_file_location("hl_candidate_policy", policy_dir / "policy.py")
    if spec is None or spec.loader is None:
        raise RuntimeError("policy.py is missing or not importable")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    if hasattr(module, "create_policy"):
        return module.create_policy(config)
    if hasattr(module, "Policy"):
        return module.Policy(config)
    raise RuntimeError("policy.py must define create_policy(config) or Policy(config)")


def run_episode(
    src_root: str,
    policy_dir: str,
    env_name: str,
    seed: int,
    output_dir: str,
    max_steps: int | None = None,
    domain_shift: bool = False,
    env_options: dict | None = None,
) -> dict:
    sys.path.insert(0, src_root)
    from hlrun.config import load_simple_yaml
    from hlrun.envs import make_env

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    policy_path = Path(policy_dir)
    config_file = policy_path / "config.yaml"
    config = load_simple_yaml(config_file) if config_file.exists() else {}

    env_kwargs: dict = {}
    if max_steps is not None:
        env_kwargs["max_steps"] = max_steps
    if domain_shift and env_name != "breakout":
        env_kwargs["domain_shift"] = True
    for k, v in (env_options or {}).items():
        if v is not None:
            env_kwargs.setdefault(k, v)
    env = make_env(env_name, **env_kwargs)

    traj_meta: dict = {}
    frames: list[dict] = []
    events: list[dict] = []
    error_text = None
    termination_reason = "policy_error"
    truncated = False
    terminated = True
    last_success = False
    policy_time_total = 0.0
    policy_time_max = 0.0
    policy_calls = 0
    min_remaining: int | None = None
    initial_bricks_count: int | None = None
    start = time.monotonic()

    try:
        observation = env.reset(seed)
        traj_meta = env.trajectory_meta()
        initial_bricks_count = observation.get("bricks_remaining")
        min_remaining = initial_bricks_count
        policy = load_policy(policy_path, config)
        if hasattr(policy, "reset"):
            policy.reset()
        frames.append(env.extract_frame(observation))

        while True:
            t0 = time.perf_counter()
            action = policy.act(observation)
            dt = time.perf_counter() - t0
            policy_time_total += dt
            policy_time_max = max(policy_time_max, dt)
            policy_calls += 1
            result = env.step(action)
            observation = result["observation"]
            info = result["info"]
            if info.get("wall_bounce") or info.get("paddle_bounce") or info.get("brick_hit"):
                events.append(
                    {
                        "step": int(getattr(env, "step_count", 0)),
                        "type": "paddle_bounce" if info.get("paddle_bounce") else ("wall_bounce" if info.get("wall_bounce") else "brick_hit"),
                        "ball_x": info.get("ball_x"),
                        "ball_y": info.get("ball_y"),
                        "paddle_x": info.get("paddle_x"),
                    }
                )
            if initial_bricks_count is not None and observation.get("bricks_remaining") is not None:
                min_remaining = min(min_remaining, int(observation["bricks_remaining"]))
            frames.append(env.extract_frame(observation))
            if result["terminated"] or result["truncated"]:
                termination_reason = result["termination_reason"]
                truncated = result["truncated"]
                terminated = result["terminated"]
                last_success = bool(result.get("success", termination_reason == "cleared"))
                break
    except Exception as exc:  # Policy failures are evaluation evidence, not platform crashes.
        error_text = "".join(traceback.format_exception_only(type(exc), exc)).strip()
        traceback.print_exc()
        termination_reason = "policy_error"
        truncated = False
        terminated = True
        last_success = False

    duration = time.monotonic() - start
    final_png = out / "final.png"
    final_png.write_bytes(env.render())

    stride = 1 if len(frames) <= 1500 else 2
    sampled_frames = frames[::stride]
    if frames and sampled_frames[-1] != frames[-1]:
        sampled_frames.append(frames[-1])

    trajectory = {
        "seed": seed,
        "environment": env_name,
        "termination_reason": termination_reason,
        "score": getattr(env, "score", observation.get("score", 0) if isinstance(observation, dict) else 0),
        "domain_shift_eval": domain_shift,
        **traj_meta,
        "frames": sampled_frames,
    }
    (out / "trajectory.json").write_text(json.dumps(trajectory, separators=(",", ":")), encoding="utf-8")

    bricks_cleared = (initial_bricks_count - min_remaining) if (initial_bricks_count is not None and min_remaining is not None) else 0
    summary = {
        "seed": seed,
        "score": getattr(env, "score", observation.get("score", 0) if isinstance(observation, dict) else 0),
        "steps": int(getattr(env, "step_count", observation.get("step", 0) if isinstance(observation, dict) else 0)),
        "duration_sec": round(duration, 4),
        "policy_time_ms_mean": round(policy_time_total * 1000 / max(1, policy_calls), 4),
        "policy_time_ms_max": round(policy_time_max * 1000, 4),
        "terminated": terminated,
        "truncated": truncated,
        "termination_reason": termination_reason,
        "success": last_success,
        "illegal_actions": int(getattr(env, "illegal_actions", 0)),
        "direction_flips": getattr(env, "direction_flips", 0),
        "bricks_cleared": bricks_cleared,
        "total_bricks": initial_bricks_count or 0,
        "action_spec": env.action_contract_text(),
        "kpis": env.episode_kpis(),
        "error": error_text,
        "events": events[-40:],
        "final_png": str(final_png),
        "trajectory": str(out / "trajectory.json"),
    }
    (out / "episode_result.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("seed", "score", "steps", "termination_reason")}))
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--src-root", required=True)
    parser.add_argument("--policy-dir", required=True)
    parser.add_argument("--env", default="breakout")
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--max-steps", type=int, default=None)
    parser.add_argument("--domain-shift", action="store_true")
    parser.add_argument("--env-options", default="{}")
    args = parser.parse_args()
    run_episode(
        args.src_root,
        args.policy_dir,
        args.env,
        args.seed,
        args.output_dir,
        args.max_steps,
        args.domain_shift,
        json.loads(args.env_options or "{}"),
    )


if __name__ == "__main__":
    main()
