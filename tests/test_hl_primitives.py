from __future__ import annotations

import json
import tempfile
import threading
import time
import unittest
from pathlib import Path

from hlrun.agent import AgentClient, NoMoreProposals
from hlrun.ledger import Ledger
from hlrun.orchestrator import ExperimentManager
from hlrun.session_agent import ExternalSessionAgent
from hlrun.versioning import PolicyRepo


class _ProbeThenStopAgent(AgentClient):
    def __init__(self):
        self.calls = 0

    def propose(self, evidence, repo_path, branch_index=0):
        self.calls += 1
        if self.calls == 1:
            (repo_path / "tests" / "probe_action_check.py").write_text(
                "import json\n"
                "from hlrun.envs import make_env\n"
                "env = make_env('breakout')\n"
                "obs = env.reset(99)\n"
                "for _ in range(40):\n"
                "    r = env.step(1)\n"
                "print('PROBE_MEASURED_MARKER action=1 moved paddle from', round(obs['paddle_x'],2), 'to', round(env.paddle_x,2))\n"
                "HLPROBE_ENV_STEPS = 40\n"
                "env.close()\n",
                encoding="utf-8",
            )
            mp = repo_path / "memory.md"
            mp.write_text(mp.read_text(encoding="utf-8") + "\n- 实测确认：动作 +1 使挡板向右加速移动。\n", encoding="utf-8")
            return type("P", (), {
                "signature": "probe_action_mapping", "change_type": "probe", "hypothesis": "measure action mapping",
                "diagnosis": "need action mapping", "expected_metric": "measure", "cost_usd": 0.0,
                "changed_files": ["tests/probe_action_check.py", "memory.md"], "rollback_commit": "",
                "to_dict": lambda self: {"signature": "probe_action_mapping", "change_type": "probe", "hypothesis": "measure action mapping"},
            })()
        self.evidence_seen = evidence
        raise NoMoreProposals("probe verified")


class HLPrimitivesTest(unittest.TestCase):
    def test_probe_execution_steps_budget_and_memory_feedforward(self):
        with tempfile.TemporaryDirectory() as td:
            mgr = ExperimentManager(Path(td) / "state")
            info = mgr.create(seeds=[1, 2, 3], holdout_seeds=[], check_holdout=False)
            agent = _ProbeThenStopAgent()
            # Use real StructuredChange instead of duck type
            from hlrun.agent import StructuredChange
            def real_propose(evidence, repo_path, branch_index=0):
                agent.calls += 1
                if agent.calls == 1:
                    (repo_path / "tests" / "probe_action_check.py").write_text(
                        "from hlrun.envs import make_env\n"
                        "env = make_env('breakout'); obs = env.reset(99)\n"
                        "for _ in range(40):\n    r = env.step(1)\n    if r['terminated'] or r['truncated']: env.reset(1)\n"

                        "print('PROBE_MEASURED_MARKER dx=', round(env.paddle_x - obs['paddle_x'], 2))\n"
                        "HLPROBE_ENV_STEPS = 40\nenv.close()\n", encoding="utf-8")
                    mp = repo_path / "memory.md"
                    mp.write_text(mp.read_text(encoding="utf-8") + "\n- 动作1向右。\n", encoding="utf-8")
                    return StructuredChange(
                        diagnosis="probe", hypothesis="measure", change_type="probe",
                        signature="probe_dir", changed_files=["tests/probe_action_check.py", "memory.md"],
                    )
                agent.evidence_seen = evidence
                raise NoMoreProposals()

            agent.propose = real_propose
            res = mgr.improve(info["experiment_dir"], agent_client=agent, max_iterations=5)
            self.assertEqual(res["stop_reason"], "agent_converged_no_more_proposals")
            ledger = Ledger(info["experiment_dir"])
            probes = [r for r in ledger.list_runs(50) if r["change_type"] == "probe"]
            self.assertEqual(len(probes), 1)
            self.assertEqual(probes[0]["status"], "probe_recorded")
            self.assertGreaterEqual(ledger.total_environment_steps(), 40)
            ev = agent.evidence_seen
            self.assertTrue(any("PROBE_MEASURED_MARKER" in f["findings"] for f in ev["recent_probe_findings"]))
            self.assertIn("动作1向右", ev["current_memory_md"])
            # Probe must not pollute dead-end memory or champion pointer
            self.assertEqual(Ledger(info["experiment_dir"]).get_meta("champion_version"), "v1")

    def test_memory_only_commit_and_external_session_handshake(self):
        with tempfile.TemporaryDirectory() as td:
            mgr = ExperimentManager(Path(td) / "state")
            info = mgr.create(seeds=[1, 2, 3], holdout_seeds=[], check_holdout=False)

            class _MemAgent(AgentClient):
                def propose(self, evidence, repo_path, branch_index=0):
                    mp = Path(repo_path) / "memory.md"
                    mp.write_text(mp.read_text(encoding="utf-8") + "\n记忆版本验证标记。\n", encoding="utf-8")
                    from hlrun.agent import StructuredChange
                    return StructuredChange(diagnosis="d", hypothesis="update memory", signature="mem_only", changed_files=["memory.md"])

            mgr.improve(info["experiment_dir"], agent_client=_MemAgent(), max_iterations=1)
            repo = PolicyRepo(Path(info["experiment_dir"]) / "policy")
            ledger = Ledger(info["experiment_dir"])
            self.assertEqual(ledger.get_meta("champion_version"), "v1")
            tags = repo._git("tag", "--list", "memory-*")
            self.assertTrue(tags)

            # ExternalSessionAgent handshake with simulated external coding agent writing files in another thread
            session_dir = Path(td) / "session"
            bridge_client = ExternalSessionAgent(session_dir, timeout_sec=15, max_poll_interval=0.05)
            repo_path = repo.path

            def external_agent():
                for _ in range(100):
                    readys = list(session_dir.glob("round_*/ready.json"))
                    if readys:
                        ready = json.loads(readys[0].read_text())
                        break
                    time.sleep(0.05)
                bdir = Path(ready["bridge_dir"])
                rdir = Path(ready["repo_path"])
                (rdir / "memory.md").write_text("external updated\n", encoding="utf-8")
                (bdir / "proposal.json").write_text(json.dumps({
                    "diagnosis": "d", "hypothesis": "h", "change_type": "structural",
                    "signature": "ext", "changed_files": ["memory.md"], "expected_metric": "m",
                }), encoding="utf-8")
                (bdir / "DONE").touch()

            th = threading.Thread(target=external_agent)
            th.start()
            ch = bridge_client.propose({"environment": {"name": "breakout"}}, repo_path)
            th.join(timeout=5)
            self.assertEqual(ch.signature, "ext")
            self.assertTrue((session_dir / "round_001_b0" / "TASK.md").exists())


if __name__ == "__main__":
    unittest.main()
