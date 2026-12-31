#!/usr/bin/env python3
"""Example external coding-agent adapter for `hlrun agent improve --command`.

Usage (after `python3 -m pip install -e .` or with PYTHONPATH pointing to src):
    hlrun agent improve latest \
      --command "python3 /absolute/path/to/examples/custom_agent.py"

Contract with HLRun:
  1. The full prompt (ending with compact evidence JSON) arrives on stdin.
  2. The script edits allowed files directly in the current working directory
     (an isolated git worktree of the policy repository).
  3. It prints ONE JSON proposal object on stdout.
"""

from __future__ import annotations

import json
import sys
from pathlib import Path

CONTROLLER = '''"""External-script bounce predictor."""

def predict_landing_x(bx, by, vx, vy, paddle_y=278.0, width=400.0, r=5.0):
    if vy <= 1e-6:
        return bx
    t = (paddle_y - by) / vy
    if t < 0 or t > 600:
        return bx
    span = width - 2 * r
    m = (bx + vx * t - r) % (2 * span)
    return r + (m if m <= span else 2 * span - m)


class BlendController:
    def __init__(self, cfg):
        self.db = float(cfg.get("deadband", 4.0))
        self.alpha = float(cfg.get("blend_alpha", 0.7))

    def reset(self):
        pass

    def act(self, s):
        bx = s["ball_x"]
        if s["ball_vy"] > 0 and s["ball_y"] < 235.0:
            land = predict_landing_x(bx, s["ball_y"], s["ball_vx"], s["ball_vy"])
            tx = (1.0 - self.alpha) * bx + self.alpha * land
        else:
            tx = bx
        d = tx - s["paddle_center"]
        return 1 if d > self.db else (-1 if d < -self.db else 0)


def build_controller(config):
    return BlendController(config)
'''

TEST = '''import sys, unittest
from pathlib import Path
sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from controller import predict_landing_x

class TestPredict(unittest.TestCase):
    def test_symmetric_walls(self):
        self.assertAlmostEqual(predict_landing_x(200, 150, 4, 4) + predict_landing_x(200, 150, -4, 4), 400.0)
'''


def main() -> None:
    prompt = sys.stdin.read()
    marker = "Evidence pack (bounded; holdout/audit seeds and scores are intentionally withheld):"
    evidence = json.loads(prompt.split(marker, 1)[1].strip())
    repo = Path.cwd()
    controller_path = repo / "controller.py"

    if "predict_landing_x" in controller_path.read_text(encoding="utf-8"):
        # No-op edit -> platform preflight cleanly rejects; real agents should instead
        # raise a converged signal or propose a fresh hypothesis.
        print(json.dumps({
            "diagnosis": "External script only implements one hypothesis and it is already present.",
            "hypothesis": "No further safe change from this minimal example script.",
            "change_type": "structural",
            "signature": "external_script_converged",
            "changed_files": [],
            "expected_metric": "none",
        }))
        return

    cfg_path = repo / "config.yaml"
    cfg = cfg_path.read_text(encoding="utf-8").replace("controller_mode: track", "controller_mode: bounce_blend")
    cfg_path.write_text(cfg + "\nblend_alpha: 0.7\n", encoding="utf-8")
    controller_path.write_text(CONTROLLER, encoding="utf-8")
    (repo / "tests" / "test_external_predict.py").write_text(TEST, encoding="utf-8")

    missed = evidence["parent"]["metrics_dev"]["failure_reasons"].get("missed_ball", 0)
    print(json.dumps({
        "diagnosis": f"External process observed missed_ball={missed} on parent dev set.",
        "hypothesis": "Blending wall-reflected landing intercepts with current x improves catch rate.",
        "change_type": "structural",
        "signature": "external_bounce_blend",
        "changed_files": ["config.yaml", "controller.py", "tests/test_external_predict.py"],
        "expected_metric": "missed_ball decreases and score_mean increases by >= 2",
    }))


if __name__ == "__main__":
    main()
