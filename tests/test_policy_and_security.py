from __future__ import annotations

import tempfile
import unittest
from pathlib import Path

from hlrun.agent import StructuredChange, extract_json_object
from hlrun.contract_checks import audit_policy_sources
from hlrun.versioning import is_path_allowed


class PolicySecurityAndContractTest(unittest.TestCase):
    def test_path_allowlist(self):
        self.assertTrue(is_path_allowed("policy.py"))
        self.assertTrue(is_path_allowed("controller.py"))
        self.assertTrue(is_path_allowed("config.yaml"))
        self.assertTrue(is_path_allowed("tests/test_bounce.py"))
        self.assertTrue(is_path_allowed("angle_model.py"))

        self.assertFalse(is_path_allowed("scoring.py"))
        self.assertFalse(is_path_allowed("environment/rules.py"))
        self.assertFalse(is_path_allowed(".git/config"))
        self.assertFalse(is_path_allowed(".github/workflows/pwn.yml"))
        self.assertFalse(is_path_allowed("../outside.py"))
        self.assertFalse(is_path_allowed("notes.md"))

    def test_source_audit_blocks_host_access(self):
        with tempfile.TemporaryDirectory() as td:
            root = Path(td)
            (root / "tests").mkdir()
            (root / "controller.py").write_text("def f():\n    return 1\n", encoding="utf-8")
            self.assertEqual(audit_policy_sources(root), [])

            (root / "controller.py").write_text("import os\nx = os.environ.get('SECRET')\n", encoding="utf-8")
            self.assertTrue(any("os" in v for v in audit_policy_sources(root)))

            (root / "cheat.py").write_text("data = open('/etc/passwd').read()\n", encoding="utf-8")
            violations = audit_policy_sources(root)
            self.assertTrue(any("open" in v for v in violations))

            # Tests are allowed to read fixture paths, so only policy modules are scanned.
            (root / "tests" / "test_x.py").write_text("from pathlib import Path\np = Path('x')\n", encoding="utf-8")
            self.assertFalse(any("tests/" in v for v in audit_policy_sources(root)))

    def test_extract_json_from_markdown_and_cli_envelope(self):
        obj = extract_json_object('Here is my change:\n```json\n{"diagnosis":"d","hypothesis":"h","changed_files":[]}\n```')
        self.assertEqual(obj["hypothesis"], "h")

        envelope = '{"type":"result","result":"```json\\n{\\"diagnosis\\":\\"d2\\",\\"hypothesis\\":\\"h2\\"}\\n```","total_cost_usd":0.12}'
        obj2 = extract_json_object(envelope)
        self.assertEqual(obj2["hypothesis"], "h2")

        with self.assertRaises(ValueError):
            extract_json_object("no json here")

    def test_structured_change_validation(self):
        change = StructuredChange.from_dict(
            {"diagnosis": "d", "hypothesis": "h", "change_type": "scalar", "changed_files": ["config.yaml"]}
        )
        self.assertEqual(change.change_type, "scalar")
        with self.assertRaises(ValueError):
            StructuredChange.from_dict({"diagnosis": "", "hypothesis": "h"})
        with self.assertRaises(ValueError):
            StructuredChange.from_dict({"diagnosis": "d", "hypothesis": "h", "change_type": "nuke"})


if __name__ == "__main__":
    unittest.main()
