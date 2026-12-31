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
) -> dict:
    sys.path.insert(0, src_root)
    from hlrun.config import load_simple_yaml
    from hlrun.envs import make_env

    out = Path(output_dir)
    out.mkdir(parents=True, exist_ok=True)
    policy_path = Path(policy_dir)
    config_file = policy_path / "config.yaml"
    config = load_simple_yaml(config_file) if config_file.exists() else {}

    env_kwargs = {"max_steps": max_steps} if max_steps is not None else {}
    env = make_env(env_name, **env_kwargs)
    initial_bricks = None
    frames = []
    events = []
    error_text = None
    policy_time_total = 0.0
    policy_time_max = 0.0
    policy_calls = 0
    start = time.monotonic()

    try:
        observation = env.reset(seed)
        initial_bricks = [dict(b) for b in observation["bricks"]]
        policy = load_policy(policy_path, config)
        if hasattr(policy, "reset"):
            policy.reset()
        frames.append(
            {
                "step": 0,
                "ball": [round(env.ball_x, 2), round(env.ball_y, 2)],
                "paddle": round(env.paddle_x, 2),
                "score": env.score,
                "bricks": list(range(len(initial_bricks))),
            }
        )
        last_brick_count = len(initial_bricks)
        min_remaining = last_brick_count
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
            if info["wall_bounce"] or info["paddle_bounce"] or info["brick_hit"]:
                events.append(
                    {
                        "step": env.step_count,
                        "type": "paddle_bounce"
                        if info["paddle_bounce"]
                        else ("wall_bounce" if info["wall_bounce"] else "brick_hit"),
                        "ball_x": info["ball_x"],
                        "ball_y": info["ball_y"],
                        "paddle_x": info["paddle_x"],
                    }
                )
            if info["bricks_remaining"] != last_brick_count:
                last_brick_count = info["bricks_remaining"]
            min_remaining = min(min_remaining, info["bricks_remaining"])
            frames.append(
                {
                    "step": env.step_count,
                    "ball": [round(env.ball_x, 2), round(env.ball_y, 2)],
                    "paddle": round(env.paddle_x, 2),
                    "score": env.score,
                    "bricks": [
                        i
                        for i, b in enumerate(initial_bricks)
                        if (b["x"], b["y"]) in {(r["x"], r["y"]) for r in observation["bricks"]}
                    ],
                }
            )
            if result["terminated"] or result["truncated"]:
                termination_reason = result["termination_reason"]
                truncated = result["truncated"]
                terminated = result["terminated"]
                break
    except Exception as exc:  # Policy failures are evaluation evidence, not platform crashes.
        error_text = "".join(traceback.format_exception_only(type(exc), exc)).strip()
        traceback.print_exc()
        termination_reason = "policy_error"
        truncated = False
        terminated = True

    duration = time.monotonic() - start
    final_png = out / "final.png"
    final_png.write_bytes(env.render())
    # Downsample long trajectories while always keeping the final frame.
    stride = 1 if len(frames) <= 1500 else 2
    sampled_frames = frames[::stride]
    if frames and sampled_frames[-1] != frames[-1]:
        sampled_frames.append(frames[-1])

    trajectory = {
        "seed": seed,
        "environment": env_name,
        "width": env.width,
        "height": env.height,
        "paddle_width": env.paddle_width,
        "paddle_height": env.paddle_height,
        "paddle_y": env.paddle_y,
        "ball_radius": env.ball_radius,
        "initial_bricks": initial_bricks or [],
        "frames": sampled_frames,
        "termination_reason": termination_reason,
        "score": env.score,
    }
    (out / "trajectory.json").write_text(json.dumps(trajectory, separators=(",", ":")), encoding="utf-8")

    summary = {
        "seed": seed,
        "score": env.score,
        "steps": env.step_count,
        "duration_sec": round(duration, 4),
        "policy_time_ms_mean": round(policy_time_total * 1000 / max(1, policy_calls), 4),
        "policy_time_ms_max": round(policy_time_max * 1000, 4),
        "terminated": terminated,
        "truncated": truncated,
        "termination_reason": termination_reason,
        "success": termination_reason == "cleared",
        "illegal_actions": env.illegal_actions,
        "direction_flips": env.direction_flips,
        "bricks_cleared": (len(initial_bricks) - min_remaining) if initial_bricks else 0,
        "total_bricks": len(initial_bricks) if initial_bricks else 0,
        "error": error_text,
        "events": events[-40:],
        "final_png": str(final_png),
        "trajectory": str(out / "trajectory.json"),
    }
    (out / "episode_result.json").write_text(json.dumps(summary, indent=2), encoding="utf-8")
    print(json.dumps({k: summary[k] for k in ("seed", "score", "steps", "termination_reason", "direction_flips")}))
    return summary


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--src-root", required=True)
    parser.add_argument("--policy-dir", required=True)
    parser.add_argument("--env", default="breakout")
    parser.add_argument("--seed", type=int, required=True)
    parser.add_argument("--output-dir", required=True)
    parser.add_argument("--max-steps", type=int, default=None)
    args = parser.parse_args()
    run_episode(
        args.src_root,
        args.policy_dir,
        args.env,
        args.seed,
        args.output_dir,
        args.max_steps,
    )


if __name__ == "__main__":
    main()
