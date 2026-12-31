from __future__ import annotations

import json
import tempfile
import threading
import time
import unittest
import urllib.request
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from hlrun.webapi.app import make_server

GOOD_CONTROLLER = '''"""Rule returned over HTTP by simulated LLM endpoint."""


def build_controller(config):
    return AdaptiveRule(config)


class AdaptiveRule:
    def __init__(self, config):
        self.pw = float(config.get("priority_weight", 3.0))
        self.cw = float(config.get("switchover_penalty", 1.5))

    def reset(self):
        pass

    def select(self, state):
        acts = state["actions"]
        best_i = len(acts) - 1
        best = float("inf")
        for i, a in enumerate(acts):
            if a.get("type") != "dispatch":
                continue
            slack = float(a.get("due_in", 30)) - float(a.get("duration_est", 8))
            val = slack - self.pw * float(a.get("priority", 1)) + self.cw * float(a.get("changeover", 0))
            if val < best:
                best = val
                best_i = i
        return best_i
'''


class WebAPIAgentJobTest(unittest.TestCase):
    def test_post_experiment_with_transient_api_key_succeeds_and_never_persists_key(self):
        secret = "sk-web-transient-secret-987654321"

        class FakeLLM(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                if self.headers.get("Authorization") != f"Bearer {secret}":
                    self.send_response(401)
                    self.end_headers()
                    self.wfile.write(b'{"error":"bad key"}')
                    return
                payload = {
                    "diagnosis": "FIFO ignores due dates and changeover costs",
                    "hypothesis": "Slack-priority-changeover rule improves on-time delivery",
                    "change_type": "structural",
                    "signature": "http_api_slack_rule",
                    # Intentionally omit changed_files to prove platform computes diff
                    "files": {
                        "controller.py": GOOD_CONTROLLER,
                        "config.yaml": "rule_mode: slack\npriority_weight: 3.0\nswitchover_penalty: 1.5\n",
                        "memory.md": "# Memory\n通过模型 API 直连写入的排程规则。\n",
                    },
                }
                resp = {
                    "choices": [{"message": {"role": "assistant", "content": json.dumps(payload)}}],
                    "usage": {"prompt_tokens": 2000, "completion_tokens": 700},
                }
                raw = json.dumps(resp).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        llm_srv = ThreadingHTTPServer(("127.0.0.1", 0), FakeLLM)
        threading.Thread(target=llm_srv.serve_forever, daemon=True).start()

        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            plat = make_server(root / "state", host="127.0.0.1", port=0, max_concurrent_jobs=1)
            threading.Thread(target=plat.serve_forever, daemon=True).start()
            base = f"http://127.0.0.1:{plat.server_address[1]}"
            try:
                payload = {
                    "name": "web-api-llm-dispatch",
                    "env": "dispatch",
                    "seeds": "1..8",
                    "disable_holdout": True,
                    "min_mean_delta": 300.0,
                    "constraints": {"kpi_on_time_rate": ">=0.3", "illegal_actions": "<=0"},
                    "max_iterations": 1,
                    "agent": "api",
                    "api_model": "mock-http-model",
                    "api_base_url": f"http://127.0.0.1:{llm_srv.server_address[1]}/v1",
                    "api_key": secret,
                }
                req = urllib.request.Request(
                    f"{base}/api/experiments",
                    data=json.dumps(payload).encode("utf-8"),
                    headers={"Content-Type": "application/json"},
                    method="POST",
                )
                with urllib.request.urlopen(req, timeout=20) as r:
                    job = json.loads(r.read())
                self.assertEqual(job["status"], "queued")
                # Returned job payload should NOT include raw api_key
                self.assertIsNone(job["params_public"].get("api_key"))

                deadline = time.time() + 120
                while time.time() < deadline:
                    with urllib.request.urlopen(f"{base}/api/jobs/{job['job_id']}", timeout=10) as r:
                        j = json.loads(r.read())
                    if j["status"] in ("succeeded", "failed", "cancelled"):
                        break
                    time.sleep(0.4)
                self.assertEqual(j["status"], "succeeded", msg=f"job error={j.get('error')}")
                self.assertEqual(j["result"]["champion_version"], "v2")

                # Scan EVERY file under root (job json, events jsonl, ledger db, manifest, snapshots) for secret
                for p in root.rglob("*"):
                    if p.is_file():
                        raw = p.read_bytes()
                        self.assertNotIn(secret.encode("utf-8"), raw, msg=f"API key leaked into {p}")
            finally:
                plat.close()
                plat.shutdown()
                plat.server_close()
        llm_srv.shutdown()
        llm_srv.server_close()


if __name__ == "__main__":
    unittest.main()
