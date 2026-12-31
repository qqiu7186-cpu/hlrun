from __future__ import annotations

import json
import os
import subprocess
import tempfile
import unittest
from pathlib import Path

from hlrun.orchestrator import ExperimentManager
from hlrun.report import write_reports
from hlrun.sandbox import SRC_ROOT, SandboxConfig, SandboxExecutor
from hlrun.ledger import Ledger

REPO_ROOT = SRC_ROOT.resolve().parent
TEMPLATE_ANT = SRC_ROOT / "hlrun" / "templates" / "ant_policy"


def find_mujoco_python() -> str | None:
    candidates = []
    if os.environ.get("HLRUN_MUJOCO_PYTHON"):
        candidates.append(os.environ["HLRUN_MUJOCO_PYTHON"])
    candidates.append(str(REPO_ROOT / ".venv-3d" / "bin" / "python"))
    for c in candidates:
        if not c or not Path(c).exists():
            continue
        p = subprocess.run([c, "-I", "-c", "import mujoco, numpy"], capture_output=True, timeout=20)
        if p.returncode == 0:
            return os.path.abspath(c)
    return None


MUJOCO_PY = find_mujoco_python()


def _keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from _keys(v)
    elif isinstance(obj, list):
        for item in obj:
            yield from _keys(item)


@unittest.skipUnless(MUJOCO_PY, "MuJoCo Python environment not installed (run make setup-3d)")
class MuJoCoAntPlatformTest(unittest.TestCase):
    def test_ant_environment_contract_determinism_and_domain_shift(self):
        script = f"""
import sys, json, math
sys.path.insert(0, {str(SRC_ROOT)!r})
from hlrun.envs import make_env
e1 = make_env('ant'); o1 = e1.reset(7)
e2 = make_env('ant'); o2 = e2.reset(7)
assert o1 == o2, 'same seed initial observations must be identical'
assert 'domain_shift' not in o1 and 'friction' not in o1, 'physics hidden params must not leak to policy'
assert not e1.is_valid_action([0.1]*7), '7 torques invalid'
assert not e1.is_valid_action([0.1]*7 + [2.0]), 'torque > 1 invalid'
assert not e1.is_valid_action([float('nan')]*8), 'NaN invalid'
r = e1.step([0.1]*8); assert r['action_valid'] and 'up_z' in r['info'] and 'distance_m' in r['info']
r_bad = e1.step('bad'); assert not r_bad['action_valid'] and r_bad['info']['illegal_actions'] >= 1
e3 = make_env('ant', domain_shift=True); o3 = e3.reset(7)
# roll deterministic gait for 30 steps and compare dev vs shifted physics trajectories
a = o1; b = o3
for _ in range(30):
    a = e1.step([0.5]*8)['observation']
    b = e3.step([0.5]*8)['observation']
assert a != b, 'domain shift must alter physical rollout'
assert e1.trajectory_meta()['view_kind'] == '3d'
e1.close(); e2.close(); e3.close()
print('OK')
"""
        proc = subprocess.run([MUJOCO_PY, "-I", "-c", script], capture_output=True, text=True, timeout=60)
        self.assertEqual(proc.returncode, 0, msg=proc.stderr)

    def test_sandbox_runs_ant_policy_and_contract_checks(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            cfg = SandboxConfig(backend="local", python_executable=MUJOCO_PY, timeout_sec=30)
            ex = SandboxExecutor(cfg)
            out_ep = ex.run_episode(TEMPLATE_ANT, seed=3, output_dir=root / "ep3", log_dir=root / "logs", env_name="ant")
            self.assertEqual(out_ep.returncode, 0, msg=Path(out_ep.stderr_path).read_text()[-500:])
            summary = json.loads((root / "ep3" / "episode_result.json").read_text())
            self.assertEqual(summary["action_spec"][:15], "act(observation")
            self.assertIn(summary["termination_reason"], ("insufficient_progress", "fallen", "target_reached"))
            contract = ex.run_contract_checks(TEMPLATE_ANT, root / "checks", env_name="ant")
            self.assertEqual(contract.returncode, 0, msg=Path(contract.stderr_path).read_text()[-500:])
            tests = ex.run_policy_tests(TEMPLATE_ANT, root / "utests")
            self.assertEqual(tests.returncode, 0, msg=Path(tests.stderr_path).read_text()[-500:])

    def test_full_3d_evolution_across_interpreter_sandboxes(self):
        with tempfile.TemporaryDirectory() as td:
            mgr = ExperimentManager(Path(td) / "state")
            info = mgr.create(env_name="ant", seeds=list(range(1, 11)), holdout_seeds=list(range(1000, 1010)), max_workers=4)
            self.assertTrue(info["baseline"]["tests_passed"])
            res = mgr.improve(info["experiment_dir"], max_iterations=6)
            self.assertEqual(res["champion_version"], "v3")
            self.assertEqual(res["stop_reason"], "agent_converged_no_more_proposals")

            exp_dir = Path(info["experiment_dir"])
            ledger = Ledger(exp_dir)
            runs = ledger.list_runs(100)
            accepted = {r["policy_version"]: r for r in runs if r["accepted"]}
            self.assertGreater(accepted["v2"]["score_mean"], accepted["v1"]["score_mean"] + 100)
            self.assertGreater(accepted["v3"]["score_mean"], accepted["v2"]["score_mean"] + 300)
            self.assertGreater(accepted["v3"]["success_rate"], 0.5)

            # Overdrive branch rejected with real fallen terminations in evidence.
            rejected = [r for r in runs if not r["accepted"] and r.get("change_type") == "scalar"]
            self.assertTrue(rejected)
            self.assertTrue(any("fallen" in (r["failure_reasons"] or {}) for r in rejected))
            self.assertTrue(all(r["failure_reasons"].get("fallen", 0) >= 5 for r in rejected))

            # Sealed physics-domain-shift holdout exists and improved strongly, without entering evidence.
            h1 = ledger.get_holdout(accepted["v1"]["run_id"])
            h3 = ledger.get_holdout(accepted["v3"]["run_id"])
            self.assertIsNotNone(h3)
            self.assertGreater(h3["score_mean"], h1["score_mean"] + 300)
            for evp in exp_dir.glob("iterations/*/evidence.json"):
                ev = json.loads(evp.read_text(encoding="utf-8"))
                self.assertNotIn("holdout", set(_keys(ev)))
                # Action contract advertised to the agent matches continuous 8-torque space.
                self.assertIn("length 8", ev["environment"]["observation_contract"])

            # 3D trajectory generated and standalone HTML replay exportable.
            v3_exp = json.loads(Path(accepted["v3"]["experiment_json"]).read_text(encoding="utf-8"))
            traj_file = v3_exp["episodes"][0]["trajectory"]
            traj = json.loads(Path(traj_file).read_text(encoding="utf-8"))
            self.assertEqual(traj["view_kind"], "3d")
            self.assertTrue(len(traj["frames"][0]["segs"]) == 12)
            self.assertTrue(Path(v3_exp["episodes"][0]["replay_html"]).exists())
            reports = write_reports(exp_dir)
            self.assertTrue(Path(reports["report_html"]).exists())


if __name__ == "__main__":
    unittest.main()
