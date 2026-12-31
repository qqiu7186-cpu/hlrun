from __future__ import annotations

import os
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path

from hlrun.evaluation import evaluate_policy
from hlrun.sandbox import SRC_ROOT, SandboxConfig, SandboxExecutor

TEMPLATE = SRC_ROOT / "hlrun" / "templates" / "default_policy"


class LocalSandboxTest(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.root = Path(self.td.name)
        self.snapshot = self.root / "snap"
        shutil.copytree(TEMPLATE, self.snapshot)

    def tearDown(self):
        self.td.cleanup()

    def test_episode_evaluation_writes_metrics_and_replays(self):
        res = evaluate_policy(
            self.snapshot, [1, 2, 3], self.root / "eval",
            sandbox_config=SandboxConfig(backend="local", timeout_sec=20, test_timeout_sec=20),
            max_workers=3,
        )
        self.assertTrue(res["tests_passed"])
        self.assertEqual(len(res["episodes"]), 3)
        self.assertEqual(res["score_mean"], round(sum(e["score"] for e in res["episodes"]) / 3, 3))
        self.assertTrue(Path(res["replay"]).exists())
        self.assertTrue((Path(res["replay"]).parent / "seed_1.html").exists())
        self.assertTrue(Path(res["episodes"][0]["final_png"]).exists())

    def test_infinite_loop_policy_times_out_and_scores_zero(self):
        # Override contract-check failure by testing evaluate_policy with tiny timeouts.
        (self.snapshot / "policy.py").write_text(
            "def create_policy(config):\n"
            "    class P:\n"
            "        def act(self, obs):\n"
            "            while True:\n"
            "                pass\n"
            "    return P()\n",
            encoding="utf-8",
        )
        res = evaluate_policy(
            self.snapshot, [1], self.root / "hang_eval",
            sandbox_config=SandboxConfig(backend="local", timeout_sec=2, test_timeout_sec=2, cpu_time_sec=1),
            max_workers=1,
        )
        self.assertFalse(res["success_rate"])
        self.assertEqual(res["episodes"][0]["termination_reason"], "timeout")
        self.assertEqual(res["score_mean"], 0)

    @unittest.skipUnless(os.environ.get("HLRUN_DOCKER_TESTS") == "1", "set HLRUN_DOCKER_TESTS=1 to run Docker sandbox tests")
    def test_docker_backend_isolates_network_and_runs_episode(self):
        docker_cfg = SandboxConfig(backend="docker", image=os.environ.get("HLRUN_DOCKER_IMAGE", "python:3.12-slim"), timeout_sec=60)
        res = evaluate_policy(self.snapshot, [1, 2], self.root / "docker_eval", sandbox_config=docker_cfg, max_workers=2)
        self.assertTrue(res["network_isolated"])
        self.assertTrue(res["tests_passed"])
        self.assertEqual(len(res["episodes"]), 2)


if __name__ == "__main__":
    unittest.main()
