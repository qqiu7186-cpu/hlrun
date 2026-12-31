from __future__ import annotations

import json
import tempfile
import threading
import time
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

from hlrun.agent import AgentClient, StructuredChange
from hlrun.ledger import Ledger
from hlrun.openai_agent import OpenAICompatAgent
from hlrun.orchestrator import ExperimentManager

GOOD_SLACK_CONTROLLER = '''"""Slack + priority + changeover aware dispatch rule (generated test payload)."""


def build_controller(config):
    return SlackController(config)


class SlackController:
    def __init__(self, config):
        self.config = dict(config)
        self.pw = float(config.get("priority_weight", 3.5))
        self.cw = float(config.get("switchover_penalty", 2.0))
        self.dw = float(config.get("duration_weight", 1.0))

    def reset(self):
        pass

    def select(self, state):
        actions = state["actions"]
        best_i = len(actions) - 1
        best_score = float("inf")
        for i, a in enumerate(actions):
            if a.get("type") != "dispatch":
                continue
            slack = float(a.get("due_in", 30)) - float(a.get("duration_est", 8)) * 1.1
            score = slack - self.pw * float(a.get("priority", 1)) + self.cw * float(a.get("changeover", 0))
            if score < best_score:
                best_score = score
                best_i = i
        return best_i
'''

BROKEN_CONTROLLER = '''def build_controller(config):
    # Intentionally violates source audit using open()
    data = open("secret.txt").read()
    return None
'''


class _MockOpenAIServer:
    """Tiny local OpenAI-compatible HTTP server for deterministic offline integration tests."""

    def __init__(self):
        self.requests: list[dict] = []
        self.mode = "repair_and_evolve"
        outer = self

        class Handler(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_POST(self):
                if self.path != "/v1/chat/completions":
                    self.send_response(404)
                    self.end_headers()
                    return
                auth = self.headers.get("Authorization")
                length = int(self.headers.get("Content-Length", 0))
                body = json.loads(self.rfile.read(length).decode("utf-8"))
                outer.requests.append({"auth": auth, "body": body})

                if outer.mode == "constraint_violation_code":
                    # Propose a rule that produces high throughput but heavy deadline misses / wrong constraint
                    payload = {
                        "diagnosis": "Greedy shortest duration ignoring due dates and setup",
                        "hypothesis": "Minimizing duration maximizes throughput (intentional anti-deadline rule for test)",
                        "change_type": "structural",
                        "signature": "greedy_shortest_ignore_due",
                        "files": {
                            "controller.py": GOOD_SLACK_CONTROLLER.replace(
                                "score = slack - self.pw * float(a.get(\"priority\", 1)) + self.cw * float(a.get(\"changeover\", 0))",
                                "score = float(a.get('duration_est', 8)) + self.cw * float(a.get('changeover', 0))",
                            ).replace("self.pw = float(config.get(\"priority_weight\", 3.5))", "self.pw = 0.0")
                        },
                    }
                else:
                    last_msg = body["messages"][-1]["content"]
                    if outer.mode == "repair_and_evolve" and len(body["messages"]) <= 2:
                        # First response: broken source (uses open()) and omits changed_files
                        payload = {
                            "diagnosis": "Initial attempt",
                            "hypothesis": "test broken code",
                            "change_type": "structural",
                            "files": {"controller.py": BROKEN_CONTROLLER},
                        }
                    elif "最短或完工量贪婪" in last_msg and outer.mode != "after_first":
                        # Second iteration: propose a no-op refactor-like payload (worse score)
                        payload = {
                            "diagnosis": "try aggressive shortest only",
                            "hypothesis": "最短或完工量贪婪规则可能更快",
                            "change_type": "scalar",
                            "signature": "aggressive_shortest_only",
                            "files": {
                                "controller.py": GOOD_SLACK_CONTROLLER.replace(
                                    "score = slack - self.pw * float(a.get(\"priority\", 1)) + self.cw * float(a.get(\"changeover\", 0))",
                                    "score = float(a.get('duration_est', 8))",
                                )
                            },
                        }
                    else:
                        # Good slack controller
                        payload = {
                            "diagnosis": "FIFO ignores due dates and changeovers; slack weighted by priority and changeover should raise on-time delivery.",
                            "hypothesis": "Minimizing slack - priority*pw + changeover*cw selects urgent orders without excessive setup changes.",
                            "change_type": "structural",
                            "signature": "priority_slack_changeover_rule",
                            "files": {
                                "controller.py": GOOD_SLACK_CONTROLLER,
                                "memory.md": "# HS Memory\n已验证：优先松弛+换线惩罚规则优于 FIFO。\n",
                            },
                        }
                content = "```json\n" + json.dumps(payload, ensure_ascii=False) + "\n```"
                resp = {
                    "id": "chatcmpl-mock",
                    "object": "chat.completion",
                    "choices": [{"index": 0, "message": {"role": "assistant", "content": content}, "finish_reason": "stop"}],
                    "usage": {"prompt_tokens": 1800, "completion_tokens": 650, "total_tokens": 2450},
                }
                raw = json.dumps(resp, ensure_ascii=False).encode("utf-8")
                self.send_response(200)
                self.send_header("Content-Type", "application/json")
                self.send_header("Content-Length", str(len(raw)))
                self.end_headers()
                self.wfile.write(raw)

        self.server = ThreadingHTTPServer(("127.0.0.1", 0), Handler)
        self.thread = threading.Thread(target=self.server.serve_forever, daemon=True)
        self.thread.start()
        self.base_url = f"http://127.0.0.1:{self.server.server_address[1]}/v1"

    def close(self):
        self.server.shutdown()
        self.server.server_close()


class DispatchLandingAndAPITest(unittest.TestCase):
    def setUp(self):
        self.mock = _MockOpenAIServer()

    def tearDown(self):
        self.mock.close()

    def test_dispatch_env_and_hard_constraint_veto(self):
        with tempfile.TemporaryDirectory() as td:
            mgr = ExperimentManager(Path(td) / "state")
            info = mgr.create(
                env_name="dispatch", seeds=list(range(1, 11)),
                holdout_seeds=list(range(1000, 1010)),
                constraints={"kpi_on_time_rate": ">=0.99"},  # Impossible 99% on-time constraint!
                min_mean_delta=100,
            )
            self.assertTrue(info["baseline"]["tests_passed"])

            # Model proposes a valid high-mean slack controller, but on_time_rate is ~0.55 << 0.99 constraint.
            agent = OpenAICompatAgent(model="mock-llm", base_url=self.mock.base_url, api_key="k-secret")
            self.mock.mode = "normal_only"
            res = mgr.improve(info["experiment_dir"], agent_client=agent, max_iterations=1)
            ledger = Ledger(info["experiment_dir"])
            rows = [r for r in ledger.list_runs() if not r["accepted"] and r["score_mean"] is not None]
            self.assertTrue(rows)
            self.assertTrue(any("hard constraint violated" in (r["rejection_reason"] or "") for r in rows))
            self.assertEqual(res["champion_version"], "v1")

    def test_openai_api_agent_full_loop_repair_budget_and_key_hygiene(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td) / "state"
            mgr = ExperimentManager(root)
            info = mgr.create(
                env_name="dispatch", seeds=list(range(1, 11)),
                holdout_seeds=list(range(1000, 1010)),
                constraints={"kpi_on_time_rate": ">=0.35", "illegal_actions": "<=0"},
                min_mean_delta=500.0,
            )
            agent = OpenAICompatAgent(
                model="mock-llm", base_url=self.mock.base_url,
                api_key="sk-TOPSECRET-MUST-NOT-PERSIST-12345",
                input_price_per_1m=1.0, output_price_per_1m=2.0,
                max_test_repairs=2,
            )
            res = mgr.improve(info["experiment_dir"], agent_client=agent, max_iterations=3)
            # Round 1: repair then accepted -> v2; Round 2: aggressive shortest-only worse -> rejected; Round 3: converges or repeats
            ledger = Ledger(info["experiment_dir"])
            self.assertIn(res["champion_version"], ("v2",))
            v2 = ledger.resolve_run("v2")
            self.assertIsNotNone(v2)
            self.assertGreater(v2["score_mean"], 5000)
            self.assertGreater(v2["cost_usd"], 0)  # cost tracked from usage tokens
            self.assertEqual(agent.tokens_used_this_run, 0)  # reset after reporting

            # Verify repair actually happened (first response had broken code, repair succeeded)
            self.assertGreaterEqual(len(self.mock.requests), 2)
            self.assertEqual(self.mock.requests[0]["auth"], "Bearer sk-TOPSECRET-MUST-NOT-PERSIST-12345")

            # Secret key MUST NOT appear in any persisted file or DB
            exp_dir = Path(info["experiment_dir"])
            for p in list(exp_dir.rglob("*.json")) + list(exp_dir.rglob("*.jsonl")):
                if p.stat().st_size < 5 * 1024 * 1024:
                    self.assertNotIn("sk-TOPSECRET-MUST-NOT-PERSIST-12345", p.read_text(encoding="utf-8", errors="ignore"), msg=str(p))
            self.assertNotIn("sk-TOPSECRET", (exp_dir / "ledger.sqlite").read_bytes().decode("latin1", errors="ignore"))

    def test_api_cost_budget_stops_loop(self):
        with tempfile.TemporaryDirectory() as td:
            mgr = ExperimentManager(Path(td) / "state")
            info = mgr.create(
                env_name="dispatch", seeds=[1, 2, 3, 4], holdout_seeds=[],
                max_api_cost_usd=0.005, check_holdout=False, min_mean_delta=1,
            )
            # First call uses 1800 prompt + 650 completion -> cost (1800*1 + 650*2)/1e6 = 0.0031; 2 calls in repair exceed 0.005!
            self.mock.mode = "repair_and_evolve"
            agent = OpenAICompatAgent(model="mock", base_url=self.mock.base_url, api_key="k", input_price_per_1m=1.0, output_price_per_1m=2.0, max_test_repairs=1)
            res = mgr.improve(info["experiment_dir"], agent_client=agent, max_iterations=5)
            self.assertTrue(res["stop_reason"] in ("api_cost_budget_exhausted", "completed"))
            ledger = Ledger(info["experiment_dir"])
            self.assertLessEqual(ledger.total_api_cost_usd(), 0.01)


if __name__ == "__main__":
    unittest.main()


class CustomEnvPluginTest(unittest.TestCase):
    def test_custom_file_plugin_with_hard_kpi_constraint(self):
        from hlrun.agent import AgentClient
        plugin = str(Path(__file__).resolve().parents[1] / "examples" / "custom_env_plugin.py") + ":InventoryReplenishmentEnv"

        class _InventoryRuleAgent(AgentClient):
            def propose(self, evidence, repo_path, branch_index=0):
                Path(repo_path, "policy.py").write_text(
                    "def create_policy(config):\n"
                    "    class P:\n"
                    "        def reset(self): pass\n"
                    "        def act(self, obs):\n"
                    "            acts = obs.get('actions') or [{'type':'hold'}]\n"
                    "            ip = obs.get('inventory_position', 200)\n"
                    "            idx = 4 if ip < 90 else (3 if ip < 150 else (2 if ip < 210 else (1 if ip < 250 else 0)))\n"
                    "            return max(0, min(idx, len(acts)-1))\n"
                    "    return P()\n",
                    encoding="utf-8",
                )
                return StructuredChange(
                    diagnosis="Baseline over-orders 50 units/day causing huge holding cost",
                    hypothesis="s,S inventory-position policy reduces holding cost while keeping fill_rate>=0.8",
                    change_type="structural", signature="inventory_ss_rule",
                    changed_files=["policy.py"],
                )

        with tempfile.TemporaryDirectory() as td:
            mgr = ExperimentManager(Path(td) / "state")
            info = mgr.create(
                env_name=plugin,
                policy_dir=str(Path(__file__).resolve().parents[1] / "src" / "hlrun" / "templates" / "dispatch_policy"),
                seeds=list(range(1, 11)), holdout_seeds=list(range(1000, 1010)),
                constraints={"kpi_fill_rate": ">=0.8"}, min_mean_delta=50,
            )
            self.assertTrue(info["baseline"]["tests_passed"])
            mgr.improve(info["experiment_dir"], agent_client=_InventoryRuleAgent(), max_iterations=1)
            ledger = Ledger(info["experiment_dir"])
            v1, v2 = ledger.resolve_run("v1"), ledger.resolve_run("v2")
            self.assertIsNotNone(v2)
            self.assertGreater(v1["kpis"]["holding_cost"], v2["kpis"]["holding_cost"])  # holding cost reduced drastically
            self.assertGreaterEqual(v2["kpis"]["fill_rate"], 0.8)
            h2 = ledger.get_holdout(v2["run_id"])
            self.assertIsNotNone(h2)
