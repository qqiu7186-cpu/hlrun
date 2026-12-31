from __future__ import annotations

import json
import threading
import time
import unittest
import urllib.error
import urllib.request
from pathlib import Path

from hlrun.orchestrator import ExperimentManager
from hlrun.sandbox import SandboxExecutor
from hlrun.webapi.app import make_server


class PlatformAPITest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        import tempfile
        cls.td = tempfile.TemporaryDirectory()
        cls.root = Path(cls.td.name)
        cls.srv = make_server(cls.root / "state", host="127.0.0.1", port=0, max_concurrent_jobs=2)
        cls.base = f"http://127.0.0.1:{cls.srv.server_address[1]}"
        cls.thread = threading.Thread(target=cls.srv.serve_forever, daemon=True)
        cls.thread.start()

    @classmethod
    def tearDownClass(cls):
        cls.srv.close()
        cls.srv.shutdown()
        cls.srv.server_close()
        cls.td.cleanup()

    def req(self, method: str, path: str, body: dict | None = None, headers: dict | None = None, expect_error: bool = False):
        data = json.dumps(body).encode("utf-8") if body is not None else None
        hdrs = {"Content-Type": "application/json"}
        if headers:
            hdrs.update(headers)
        req = urllib.request.Request(self.base + path, data=data, headers=hdrs, method=method)
        try:
            with urllib.request.urlopen(req, timeout=30) as resp:
                raw = resp.read()
                ct = resp.headers.get("Content-Type", "")
                return resp.status, (json.loads(raw) if "application/json" in ct else raw), dict(resp.headers)
        except urllib.error.HTTPError as e:
            try:
                raw = e.read()
                hdrs = dict(e.headers)
                code = e.code
            finally:
                e.close()
            if not expect_error:
                raise AssertionError(f"{method} {path} -> {code}: {raw[:500]}") from None
            return code, json.loads(raw or b"{}"), hdrs

    def wait_job(self, job_id: str, timeout: float = 90.0) -> dict:
        deadline = time.time() + timeout
        while time.time() < deadline:
            _, job, _ = self.req("GET", f"/api/jobs/{job_id}")
            if job["status"] in ("succeeded", "failed", "cancelled", "interrupted"):
                return job
            time.sleep(0.25)
        raise AssertionError(f"Job {job_id} did not finish within {timeout}s")

    def test_01_health_template_and_input_validation(self):
        st, health, _ = self.req("GET", "/api/health")
        self.assertEqual(st, 200)
        self.assertTrue(health["ok"])
        self.assertTrue(health["scheduler"]["max_concurrent"] >= 1)

        _, tpl, _ = self.req("GET", "/api/template")
        self.assertIn("policy.py", tpl["files"])
        self.assertIn("controller.py", tpl["files"])

        # Overlapping seeds rejected synchronously with HTTP 400.
        st, err, _ = self.req("POST", "/api/experiments", {"seeds": "1,2,3", "holdout_seeds": "3,4", "max_iterations": 0}, expect_error=True)
        self.assertEqual(st, 400)
        # Cross-origin write rejected.
        st, _, _ = self.req("POST", "/api/experiments", {"max_iterations": 0}, headers={"Origin": "https://evil.example"}, expect_error=True)
        self.assertEqual(st, 403)
        # Path traversal in custom policy rejected.
        st, _, _ = self.req("POST", "/api/experiments", {"policy_files": {"policy.py": "x=1", "../evil.py": "y=2"}, "max_iterations": 0}, expect_error=True)
        self.assertEqual(st, 400)
        # Syntax error in custom policy rejected before queueing.
        st, _, _ = self.req("POST", "/api/experiments", {"policy_files": {"policy.py": "def broken(:\n"}, "max_iterations": 0}, expect_error=True)
        self.assertEqual(st, 400)

    def test_02_create_evolve_replay_compare_files_and_rollback(self):
        _, job, _ = self.req("POST", "/api/experiments", {
            "name": "web-full-flow", "seeds": "1..10", "disable_holdout": True,
            "max_iterations": 3, "agent": "demo", "branches": 1,
        })
        self.assertEqual(job["status"], "queued")
        done = self.wait_job(job["job_id"], timeout=120)
        self.assertEqual(done["status"], "succeeded", msg=str(done.get("error")))
        exp_id = done["experiment_id"]
        self.assertIsNotNone(exp_id)
        self.assertTrue(len(done["log_lines"]) > 10)

        _, detail, _ = self.req("GET", f"/api/experiments/{exp_id}")
        self.assertEqual(detail["summary"]["champion_version"], "v3")
        self.assertGreaterEqual(len(detail["runs"]), 3)

        # Continue evolve via another background job: converged DemoAgent stops cleanly without failing.
        _, job2, _ = self.req("POST", f"/api/experiments/{exp_id}/improve", {"agent": "demo", "max_iterations": 2})
        done2 = self.wait_job(job2["job_id"], timeout=60)
        self.assertEqual(done2["status"], "succeeded")

        # Version detail (committed + rejected uncommitted diff & files).
        _, v2, _ = self.req("GET", f"/api/experiments/{exp_id}/versions/v2")
        self.assertEqual(v2["version"]["policy_version"], "v2")
        self.assertIn("controller.py", v2["files"])
        self.assertIn("controller.py", v2["diff"])
        rejected = [r for r in detail["runs"] if not r["accepted"] and r["change_type"] != "operator_eval"]
        self.assertTrue(rejected)
        _, rej_detail, _ = self.req("GET", f"/api/experiments/{exp_id}/versions/{rejected[0]['run_id']}")
        self.assertIsInstance(rej_detail["diff"], str)

        # Compare API has per-seed deltas.
        _, cmp, _ = self.req("GET", f"/api/experiments/{exp_id}/compare?from=v1&to=v2")
        self.assertGreater(cmp["delta_b_minus_a"]["score_mean"], 0)
        self.assertEqual(len(cmp["per_seed"]), 10)

        # Trajectory JSON and PNG endpoints + logs.
        _, traj, _ = self.req("GET", f"/api/experiments/{exp_id}/runs/{v2['version']['run_id']}/episodes/1/trajectory")
        self.assertEqual(traj["seed"], 1)
        self.assertTrue(len(traj["frames"]) > 10)
        st, png, hdrs = self.req("GET", f"/api/experiments/{exp_id}/runs/{v2['version']['run_id']}/episodes/1/final.png")
        self.assertEqual(st, 200)
        self.assertTrue(png.startswith(b"\x89PNG"))
        _, logs, _ = self.req("GET", f"/api/experiments/{exp_id}/runs/{v2['version']['run_id']}/logs/1")
        self.assertIn("seed", logs["stdout"])
        self.assertEqual(self.req("GET", f"/api/experiments/{exp_id}/files?ref=v2")[0], 200)

        # Manual rollback to v1 moves champion pointer non-destructively.
        st, rb, _ = self.req("POST", f"/api/experiments/{exp_id}/rollback", {"ref": "v1", "confirm": True})
        self.assertEqual(st, 200)
        self.assertEqual(rb["summary"]["champion_version"], "v1")

        # Static SPA root serves built assets or explicit 503 message if not yet built.
        req = urllib.request.Request(self.base + "/")
        try:
            with urllib.request.urlopen(req, timeout=10) as r:
                self.assertIn(b"<html", r.read().lower()[:500])
        except urllib.error.HTTPError as e:
            try:
                self.assertIn(e.code, (404, 503))
            finally:
                e.close()

    def test_03_cancel_running_command_agent_fast_and_resume(self):
        mgr = ExperimentManager(self.srv.manager.root)
        info = mgr.create(seeds=list(range(1, 6)), holdout_seeds=[], audit_seeds=[], check_holdout=False, max_workers=4, experiment_id="cancel-target")
        exp_id = info["experiment_id"]

        slow_cmd = "python3 -c \"import sys,time; sys.stdin.read(); time.sleep(45)\""
        _, job, _ = self.req("POST", f"/api/experiments/{exp_id}/improve", {"agent": "command", "command": slow_cmd, "max_iterations": 2, "agent_timeout_sec": 120})
        deadline = time.time() + 15
        while time.time() < deadline:
            _, j, _ = self.req("GET", f"/api/jobs/{job['job_id']}")
            if j["status"] == "running" and time.time() - time.mktime(time.strptime(j["started_at"][:19], "%Y-%m-%dT%H:%M:%S")) >= 1:
                break
            time.sleep(0.2)

        t0 = time.time()
        st, cancelled, _ = self.req("POST", f"/api/jobs/{job['job_id']}/cancel", {})
        self.assertEqual(st, 200)
        done = self.wait_job(job["job_id"], timeout=12)
        elapsed = time.time() - t0
        self.assertEqual(done["status"], "cancelled")
        self.assertLess(elapsed, 10, msg=f"Cancellation took too long ({elapsed:.1f}s)")

        # Experiment repo restored cleanly to champion and can be resumed/evolved again.
        detail = self.req("GET", f"/api/experiments/{exp_id}")[1]
        self.assertEqual(detail["champion_version"], "v1")
        # Resume API on cancelled job queues a fresh improve job (use demo so it finishes).
        # Mark custom command preserved on resume, so test direct submit via job params instead: just verify resume responds 202 and is cancellable.
        st, resumed, _ = self.req("POST", f"/api/jobs/{job['job_id']}/resume", {})
        self.assertEqual(st, 202)
        self.req("POST", f"/api/jobs/{resumed['job_id']}/cancel", {})
        self.wait_job(resumed["job_id"], timeout=10)

    def test_04_sandbox_cancel_event_kills_process_group(self):
        import tempfile
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            snap = root / "snap"
            snap.mkdir()
            (snap / "policy.py").write_text("def create_policy(c): return None\n", encoding="utf-8")
            ev = threading.Event()
            timer = threading.Timer(0.4, ev.set)
            timer.start()
            from hlrun.sandbox import SandboxConfig
            t0 = time.time()
            outcome = SandboxExecutor(SandboxConfig(timeout_sec=30), cancel_event=ev)._execute(
                ["python3", "-c", "import time; time.sleep(30)"], root, root / "o.log", root / "e.log", 30,
            )
            timer.cancel()
            self.assertTrue(outcome.cancelled)
            self.assertLess(time.time() - t0, 5)

    def test_05_interrupted_jobs_marked_resumable_on_restart(self):
        # Simulate a stale running record on disk before JobManager loads it.
        jobs_dir = Path(self.srv.manager.root) / "platform_jobs" / "job-fake-stale"
        jobs_dir.mkdir(parents=True, exist_ok=True)
        fake = {
            "job_id": "job-fake-stale", "type": "improve", "label": "stale", "experiment_id": None,
            "status": "running", "created_at": "2026-12-31T00:00:00", "params_public": {}, "progress": {},
        }
        (jobs_dir / "job.json").write_text(json.dumps(fake), encoding="utf-8")
        from hlrun.webapi.jobs import JobManager
        jm = JobManager(self.srv.manager, max_concurrent=1)
        try:
            loaded = jm.get_job("job-fake-stale")
            self.assertEqual(loaded["status"], "interrupted")
            self.assertTrue(loaded["resumable"])
        finally:
            jm.close()


if __name__ == "__main__":
    unittest.main()
