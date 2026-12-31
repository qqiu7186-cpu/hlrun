from __future__ import annotations

import json
import tempfile
import unittest
from pathlib import Path

from hlrun.agent import AgentClient, CommandAgentClient, StructuredChange
from hlrun.ledger import Ledger
from hlrun.orchestrator import ExperimentManager
from hlrun.report import write_reports
from hlrun.sandbox import SRC_ROOT
from hlrun.versioning import PolicyRepo

DEV_SEEDS = list(range(1, 11))
HOLDOUT_SEEDS = list(range(1000, 1010))


class _EmptyEditAgent(AgentClient):
    def propose(self, evidence, repo_path, branch_index=0):
        return StructuredChange(diagnosis="no change", hypothesis="noop", signature="noop")


class _CheatingAgent(AgentClient):
    def propose(self, evidence, repo_path, branch_index=0):
        (repo_path / "leak.py").write_text("import os\nTOKEN = os.environ.get('HOME')\n", encoding="utf-8")
        return StructuredChange(
            diagnosis="try host env access", hypothesis="cheat", signature="env_leak",
            changed_files=["leak.py"],
        )


class _ForbiddenFileAgent(AgentClient):
    def propose(self, evidence, repo_path, branch_index=0):
        (repo_path / "scoring.py").write_text("SCORE = 999999\n", encoding="utf-8")
        return StructuredChange(
            diagnosis="edit scorer", hypothesis="cheat score", signature="scorer_edit",
            changed_files=["scoring.py"],
        )


def _keys(obj):
    if isinstance(obj, dict):
        for k, v in obj.items():
            yield k
            yield from _keys(v)
    elif isinstance(obj, list):
        for item in obj:
            yield from _keys(item)


class EvolutionLoopTest(unittest.TestCase):
    def setUp(self):
        self.td = tempfile.TemporaryDirectory()
        self.root = Path(self.td.name) / "state"
        self.mgr = ExperimentManager(self.root)

    def tearDown(self):
        self.td.cleanup()

    def test_full_closed_loop_accept_rollback_refactor_and_holdout_hygiene(self):
        info = self.mgr.create(seeds=DEV_SEEDS, holdout_seeds=HOLDOUT_SEEDS, max_workers=4)
        exp_dir = Path(info["experiment_dir"])
        res = self.mgr.improve(str(exp_dir), max_iterations=5)
        self.assertEqual(res["stop_reason"], "agent_converged_no_more_proposals")
        self.assertEqual(res["champion_version"], "v3")

        ledger = Ledger(exp_dir)
        v1 = ledger.resolve_run("v1")
        v2 = ledger.resolve_run("v2")
        self.assertGreater(v2["score_mean"], v1["score_mean"])
        # Rejected tunnel-bias proposal recorded in append-only trail and rejected rows.
        runs = ledger.list_runs(1000)
        tunnel_rows = [r for r in runs if (r["proposal"] or {}).get("signature") == "aggressive_tunnel_bias"]
        self.assertTrue(tunnel_rows)
        self.assertTrue(all(not r["accepted"] for r in tunnel_rows))

        # Sealed holdout improved (platform only, never fed into evidence packs).
        h_v1, h_v2 = ledger.get_holdout(v1["run_id"]), ledger.get_holdout(v2["run_id"])
        self.assertIsNotNone(h_v1)
        self.assertIsNotNone(h_v2)
        self.assertGreater(h_v2["score_mean"], h_v1["score_mean"])
        for ev_path in exp_dir.glob("iterations/*/evidence.json"):
            ev = json.loads(ev_path.read_text(encoding="utf-8"))
            self.assertNotIn("holdout", set(_keys(ev)))

        # Working tree clean and champion tag resolves.
        repo = PolicyRepo(exp_dir / "policy")
        self.assertEqual(repo.changed_files(), [])
        self.assertEqual(repo.resolve_commit("v3"), repo.resolve_commit("champion"))

        # JSONL append-only trail contains both trial and decision events and is valid JSON.
        lines = [json.loads(l) for l in (exp_dir / "trials.jsonl").read_text(encoding="utf-8").splitlines() if l.strip()]
        events = {l["event"] for l in lines}
        self.assertEqual(events, {"trial", "decision"})

        reports = write_reports(exp_dir)
        self.assertTrue(Path(reports["report_html"]).stat().st_size > 2000)
        self.assertTrue(Path(reports["summary_csv"]).read_text(encoding="utf-8").startswith("run_id,"))

        cmp = self.mgr.compare(str(exp_dir), "v1", "v2")
        self.assertGreater(cmp["delta_b_minus_a"]["score_mean"], 0)
        self.assertIn("controller.py", cmp["diff"])

    def test_parallel_branches_select_best(self):
        info = self.mgr.create(seeds=DEV_SEEDS, holdout_seeds=[], check_holdout=False, max_workers=4)
        res = self.mgr.improve(info["experiment_dir"], max_iterations=1, branches=3)
        b0 = res["history"][0]["branches"]
        scores = {b["branch_index"]: b["score_mean"] for b in b0}
        self.assertEqual(scores[0], max(scores.values()))
        winner = [b for b in b0 if b["accepted"]]
        self.assertEqual(len(winner), 1)
        self.assertEqual(winner[0]["branch_index"], 0)

    def test_preflight_rejects_forbidden_scoring_edit(self):
        info = self.mgr.create(seeds=DEV_SEEDS, holdout_seeds=[], check_holdout=False)
        res = self.mgr.improve(info["experiment_dir"], agent_client=_ForbiddenFileAgent(), max_iterations=2)
        ledger = Ledger(info["experiment_dir"])
        bad = [r for r in ledger.list_runs() if (r["proposal"] or {}).get("signature") == "scorer_edit"]
        self.assertTrue(bad)
        self.assertTrue(all("forbidden" in (r["rejection_reason"] or "") for r in bad))
        self.assertEqual(res["champion_version"], "v1")

    def test_source_audit_cheating_agent_never_scores(self):
        info = self.mgr.create(seeds=DEV_SEEDS, holdout_seeds=[], check_holdout=False)
        res = self.mgr.improve(info["experiment_dir"], agent_client=_CheatingAgent(), max_iterations=1)
        ledger = Ledger(info["experiment_dir"])
        rows = ledger.list_runs()
        cheated = [r for r in rows if (r["proposal"] or {}).get("signature") == "env_leak"]
        self.assertTrue(cheated)
        self.assertFalse(cheated[0]["accepted"])
        # Rejected at test/source-audit stage: zero dev seeds executed.
        self.assertIsNone(cheated[0]["score_mean"])
        self.assertIn("rejected_tests", cheated[0]["rejection_reason"])
        self.assertEqual(res["champion_version"], "v1")

    def test_stall_guard_stops_noop_loop(self):
        info = self.mgr.create(seeds=DEV_SEEDS, holdout_seeds=[], check_holdout=False)
        res = self.mgr.improve(info["experiment_dir"], agent_client=_EmptyEditAgent(), max_iterations=10)
        self.assertTrue(res["stop_reason"].startswith("stalledSearch"))
        self.assertEqual(res["iterations_run"], 4)  # default stall_abort_after

    def test_external_command_agent_end_to_end(self):
        example = Path(SRC_ROOT).resolve().parent / "examples" / "custom_agent.py"
        info = self.mgr.create(seeds=DEV_SEEDS, holdout_seeds=[], check_holdout=False)
        client = CommandAgentClient(f"python3 {example}", timeout_sec=60)
        res = self.mgr.improve(info["experiment_dir"], agent_client=client, max_iterations=1)
        self.assertEqual(res["champion_version"], "v2")


if __name__ == "__main__":
    unittest.main()
