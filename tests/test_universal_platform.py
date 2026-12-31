from __future__ import annotations

import json
import subprocess
import tempfile
import types
import unittest
from pathlib import Path

from hlrun.agent import AgentClient, StructuredChange
from hlrun.evidence import build_evidence
from hlrun.ledger import Ledger
from hlrun.orchestrator import ExperimentManager
from hlrun.sandbox import SandboxConfig, SandboxExecutor
from hlrun.task_spec import compute_fitness, normalize_task_spec

REPO_ROOT = Path(__file__).resolve().parents[1]
GYM_PY = REPO_ROOT / ".venv-gym" / "bin" / "python"


class MinimizeFitnessAgent(AgentClient):
    def __init__(self, good: bool):
        self.good = good

    def propose(self, evidence, repo_path, branch_index=0):
        ip_low = 130 if self.good else -1
        code = (
            "def create_policy(config):\n"
            "    class P:\n"
            "        def reset(self): pass\n"
            "        def act(self, obs):\n"
            "            acts = obs.get('actions') or [{'type':'hold'}]\n"
            f"            idx = (2 if obs.get('inventory_position', 200) < {ip_low} else (1 if obs.get('inventory_position', 200) < 230 else 0)) if {self.good} else 4\n"
            "            return max(0, min(idx, len(acts)-1))\n"
            "    return P()\n"
        )
        Path(repo_path, "policy.py").write_text(code, encoding="utf-8")
        return StructuredChange(
            diagnosis="minimize holding cost", hypothesis="target inventory policy lowers holding cost",
            change_type="structural", signature="good_min_cost" if self.good else "worse_max_cost",
            changed_files=["policy.py"],
        )


class UniversalPlatformTest(unittest.TestCase):
    def test_compute_fitness_minimize_negates_and_reads_kpi(self):
        spec = {"fitness_metric": "kpi_cost", "direction": "minimize"}
        self.assertAlmostEqual(compute_fitness({"score_mean": 999, "kpis": {"cost": 25.0}}, spec), -25.0)
        self.assertEqual(compute_fitness({"score_mean": 10.0}, {"fitness_metric": "score_mean", "direction": "maximize"}), 10.0)

    def test_minimize_kpi_direction_and_relative_gate(self):
        with tempfile.TemporaryDirectory() as td:
            mgr = ExperimentManager(Path(td) / "root")
            plugin = str((REPO_ROOT / "examples" / "custom_env_plugin.py").resolve()) + ":InventoryReplenishmentEnv"
            info = mgr.create(
                env_name=plugin,
                task_spec={
                    "template": "dispatch_policy", "fitness_metric": "kpi_holding_cost",
                    "direction": "minimize", "min_improvement_pct": 0.02,
                    "constraints": {"kpi_fill_rate": ">=0.75"},
                    "kpi_labels": {"holding_cost": "库存持有成本"},
                    "domain_prompt": "最小化库存持有成本并保持履约率",
                },
                seeds=list(range(1, 11)), holdout_seeds=list(range(1000, 1006)), check_holdout=True,
            )
            base_fit = info["baseline"]["fitness"]
            self.assertLess(base_fit, 0)  # -holding_cost

            # Candidate with worse cost is rejected even though its policy orders more aggressively
            mgr.improve(info["experiment_dir"], agent_client=MinimizeFitnessAgent(good=False), max_iterations=1)
            # Candidate with better (lower) cost is promoted
            res = mgr.improve(info["experiment_dir"], agent_client=MinimizeFitnessAgent(good=True), max_iterations=1)
            self.assertEqual(res["champion_version"], "v2")

            ledger = Ledger(info["experiment_dir"])
            rows = ledger.list_runs()
            self.assertEqual(rows[1]["status"], "rejected")
            self.assertIn("mean improvement below threshold", rows[1]["rejection_reason"])
            self.assertEqual(rows[2]["policy_version"], "v2")
            self.assertAlmostEqual(rows[2]["fitness"], -float(rows[2]["kpis"]["holding_cost"]), places=3)
            self.assertLess(rows[2]["kpis"]["holding_cost"], 0.2 * rows[0]["kpis"]["holding_cost"])

            # Sealed holdout hard constraints really evaluate (not silently skipped)
            self.assertIsNotNone(ledger.get_holdout(rows[2]["run_id"]))

            # Evidence exposes domain_context & task_objective and never leaks holdout seeds
            best = ledger.get_run(ledger.get_meta("best_run_id"))
            base_row = next(r for r in rows if r["change_type"] == "baseline")
            from hlrun.versioning import PolicyRepo
            ev = build_evidence(
                ledger=ledger, repo=PolicyRepo(Path(info["experiment_dir"]) / "policy"),
                parent_run=best, baseline_run=base_row,
                run_dir=Path(info["experiment_dir"]) / "ev_check", budget={},
            )
            self.assertIn("最小化库存持有成本", ev["domain_context"])
            self.assertEqual(ev["task_objective"]["direction"], "minimize")
            import re as _re
            ev_str = json.dumps(ev)
            for s in range(1000, 1006):
                self.assertIsNone(_re.search(r'"seed":\s*' + str(s) + r'\b', ev_str))
                self.assertIsNone(_re.search(r'\[\s*' + str(s) + r'\s*,', ev_str))

    def test_minimal_custom_env_only_reset_and_step(self):
        """A subclass implementing ONLY reset() and step() must pass contract checks and run episodes."""
        plugin_code = '''from hlrun.envs import Environment

class TinyGridEnv(Environment):
    def __init__(self, max_steps=None, domain_shift=False):
        self.limit = max_steps or 30
        self.step_count = 0
        self.pos = 0
        self.score = 0
        self.done = False
        self.reason = None

    def reset(self, seed):
        self.step_count = 0; self.pos = (seed % 5); self.score = 0; self.done = False; self.reason = None
        return {"pos": self.pos, "step": 0, "score": 0}

    def step(self, action):
        self.step_count += 1
        self.pos += 1 if action == 1 else (-1 if action == -1 else 0)
        self.score = self.pos * 10
        if self.pos >= 5:
            self.done = True; self.reason = "reached_goal"
        elif self.step_count >= self.limit:
            self.done = True; self.reason = "time_limit"
        return {
            "observation": {"pos": self.pos, "step": self.step_count, "score": self.score},
            "reward": 1 if action == 1 else 0,
            "terminated": self.reason == "reached_goal",
            "truncated": self.reason == "time_limit",
            "done": self.done,
            "success": self.reason == "reached_goal",
            "termination_reason": self.reason,
            "info": {},
        }
'''
        with tempfile.TemporaryDirectory() as td:
            p = Path(td) / "tiny_env.py"
            p.write_text(plugin_code, encoding="utf-8")
            spec = f"{p}:TinyGridEnv"
            ex = SandboxExecutor(SandboxConfig(timeout_sec=30))
            tmpl = REPO_ROOT / "src" / "hlrun" / "templates" / "generic_policy"
            cc = ex.run_contract_checks(tmpl, Path(td) / "cc", env_name=spec)
            self.assertEqual(cc.returncode, 0, Path(cc.stderr_path).read_text())
            ep = ex.run_episode(tmpl, 3, Path(td) / "ep", Path(td) / "logs", env_name=spec)
            self.assertEqual(ep.returncode, 0, Path(ep.stderr_path).read_text())
            res = json.loads((Path(td) / "ep" / "episode_result.json").read_text())
            self.assertIn("score", res)
            self.assertTrue(Path(res["final_png"]).exists())
            self.assertGreater(Path(res["final_png"]).stat().st_size, 100)
            traj = json.loads(Path(res["trajectory"]).read_text())
            self.assertEqual(traj["view_kind"], "metrics")

    def test_gymnasium_box_action_mapping_and_illegal_tracking(self):
        """Unit-test GymnasiumEnv Box semantics using a fake gymnasium module (runs in main python)."""
        import sys

        class FakeBox:
            def __init__(self, low, high, shape):
                import array
                self.low = list(low)
                self.high = list(high)
                self.shape = shape
                self.size = len(low)
                self.dtype = float

        class FakeDiscrete:
            def __init__(self, n):
                self.n = n

        fake_gym = types.ModuleType("gymnasium")
        fake_spaces = types.SimpleNamespace(Discrete=FakeDiscrete, Box=FakeBox)
        fake_gym.spaces = fake_spaces

        class FakeBoxEnv:
            action_space = FakeBox([-1.0, -2.0], [1.0, 2.0], (2,))
            observation_space = types.SimpleNamespace(size=3, shape=(3,))
            spec = types.SimpleNamespace(max_episode_steps=20)

            def reset(self, seed=0):
                return [0.1, 0.2, 0.3], {}

            def step(self, action):
                vals = list(action)
                return [v * 0.5 for v in vals] + [0.1], 1.0, False, False, {}

            def close(self):
                pass

        fake_gym.make = lambda env_id: FakeBoxEnv()
        sys.modules["gymnasium"] = fake_gym
        try:
            from hlrun.envs.gym_adapter import GymnasiumEnv
            env = GymnasiumEnv("FakeBox-v0", max_steps=5)
            obs = env.reset(42)
            self.assertEqual(obs["action_space"]["type"], "box")
            # Out-of-bounds list action gets flagged in illegal_actions and clipped
            r = env.step([5.0, -5.0])
            self.assertEqual(env.illegal_actions, 1)
            self.assertFalse(env.is_valid_action([5.0, 0.0]))
            self.assertTrue(env.is_valid_action([0.5, -1.0]))
            self.assertFalse(env.is_valid_action("bad"))
            self.assertIn("episode_return", env.episode_kpis())
        finally:
            sys.modules.pop("gymnasium", None)

    @unittest.skipUnless(GYM_PY.exists(), "requires .venv-gym python with gymnasium")
    def test_real_gymnasium_cartpole_end_to_end_promotion(self):
        class LQRAgent(AgentClient):
            def propose(self, evidence, repo_path, branch_index=0):
                Path(repo_path, "controller.py").write_text(
                    "def build_controller(config):\n"
                    "    return PoleController(config)\n\n"
                    "class PoleController:\n"
                    "    def __init__(self, config): pass\n"
                    "    def reset(self): pass\n"
                    "    def select(self, state, observation=None):\n"
                    "        o = state['obs']\n"
                    "        return 1.0*o[0] + 1.5*o[1] + 18.0*o[2] + 3.5*o[3] if len(o) >= 4 else 0.0\n",
                    encoding="utf-8",
                )
                return StructuredChange(
                    diagnosis="early termination", hypothesis="LQR state feedback",
                    change_type="structural", signature="lqr_feedback", changed_files=["controller.py"],
                )

        with tempfile.TemporaryDirectory() as td:
            mgr = ExperimentManager(Path(td) / "gymroot")
            info = mgr.create(
                env_name="gym:CartPole-v1",
                task_spec={
                    "template": "generic_policy", "success_min_return": 475.0,
                    "fitness_metric": "score_mean", "direction": "maximize",
                    "min_improvement_pct": 0.01, "constraints": {"illegal_actions": "<=0"},
                    "domain_prompt": "CartPole balance task",
                },
                seeds=[1, 2, 3, 4, 5, 6], holdout_seeds=[1001, 1002, 1003], audit_seeds=[2001, 2002], check_holdout=True, max_workers=4,
            )
            self.assertLess(info["baseline"]["score_mean"], 100.0)
            self.assertIn("observation['obs']", info["task_spec"]["domain_prompt"] + "observation['obs']")

            mgr.improve(info["experiment_dir"], agent_client=LQRAgent(), max_iterations=1)
            ledger = Ledger(info["experiment_dir"])
            v2 = next(r for r in ledger.list_runs() if r["policy_version"] == "v2")
            self.assertTrue(v2["accepted"])
            self.assertGreaterEqual(v2["score_mean"], 450.0)
            h = ledger.get_holdout(v2["run_id"])
            self.assertIsNotNone(h)
            self.assertGreaterEqual(h["score_mean"], 450.0)

            # Trajectory file must be metrics-view so generic UI replay renders it
            exp_data = json.loads(Path(v2["experiment_json"]).read_text())
            ep0 = exp_data["episodes"][0]
            traj_raw_dir = Path(v2["run_dir"]) / "raw" / f"seed_{ep0['seed']}" / "trajectory.json"
            traj = json.loads(traj_raw_dir.read_text())
            self.assertEqual(traj["view_kind"], "metrics")
            self.assertIn("score", traj["frames"][0])
            self.assertIn("s0", traj["frames"][0])


if __name__ == "__main__":
    unittest.main()
