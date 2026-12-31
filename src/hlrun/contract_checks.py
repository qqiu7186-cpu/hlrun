"""Platform-owned source audit and behavioral policy checks.

Lives outside the agent-editable repository and is executed read-only in the
sandbox. Policies receive observations in memory only; they must not read host
files, environment secrets, or spawn network/process side channels.
"""

from __future__ import annotations

import argparse
import ast
import random
import sys
from pathlib import Path

FORBIDDEN_IMPORT_ROOTS = {
    "os", "subprocess", "socket", "ctypes", "urllib", "http", "requests",
    "multiprocessing", "pathlib", "shutil", "signal", "threading", "importlib",
}
FORBIDDEN_CALL_NAMES = {"open", "eval", "exec", "__import__", "compile", "input"}


def audit_policy_sources(policy_dir: str | Path) -> list[str]:
    """Return a list of source-audit violations in non-test policy modules."""
    policy_dir = Path(policy_dir)
    violations: list[str] = []
    for path in sorted(policy_dir.rglob("*.py")):
        rel_parts = path.relative_to(policy_dir).parts
        if ".git" in rel_parts or "__pycache__" in rel_parts or rel_parts[0] == "tests":
            continue
        rel = path.relative_to(policy_dir).as_posix()
        try:
            tree = ast.parse(path.read_text(encoding="utf-8"))
        except SyntaxError as exc:
            violations.append(f"{rel}: SyntaxError: {exc}")
            continue
        for node in ast.walk(tree):
            if isinstance(node, ast.Import):
                for alias in node.names:
                    root = alias.name.split(".")[0]
                    if root in FORBIDDEN_IMPORT_ROOTS:
                        violations.append(f"{rel}:{node.lineno}: forbidden import '{alias.name}' (policy must only transform observations)")
            elif isinstance(node, ast.ImportFrom):
                root = (node.module or "").split(".")[0]
                if root in FORBIDDEN_IMPORT_ROOTS:
                    violations.append(f"{rel}:{node.lineno}: forbidden import 'from {node.module} import ...'")
            elif isinstance(node, ast.Call):
                name = node.func.id if isinstance(node.func, ast.Name) else (
                    node.func.attr if isinstance(node.func, ast.Attribute) else ""
                )
                if name in FORBIDDEN_CALL_NAMES:
                    violations.append(f"{rel}:{node.lineno}: forbidden call '{name}()' (file/network/dynamic code access is disallowed)")
    return violations


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--src-root", required=True)
    parser.add_argument("--policy-dir", required=True)
    parser.add_argument("--env", default="breakout")
    parser.add_argument("--env-options", default="{}")
    args = parser.parse_args()
    import json
    sys.path.insert(0, args.src_root)

    from hlrun.config import load_simple_yaml
    from hlrun.envs import make_env
    from hlrun.worker import load_policy

    source_violations = audit_policy_sources(args.policy_dir)
    if source_violations:
        raise AssertionError("Policy source audit failed:\n  " + "\n  ".join(source_violations[:12]))

    env = make_env(args.env, **(json.loads(args.env_options or "{}")))
    policy_dir = Path(args.policy_dir)
    config_file = policy_dir / "config.yaml"
    config = load_simple_yaml(config_file) if config_file.exists() else {}
    policy = load_policy(policy_dir, config)
    if hasattr(policy, "reset"):
        policy.reset()

    rng = random.Random(12345)
    for i in range(120):
        obs = env.sample_synthetic_observation(rng, i)
        action = policy.act(obs)
        if not env.is_valid_action(action):
            raise AssertionError(f"Invalid action {action!r} for env {args.env} on synthetic observation {i}")
    env.close()
    print(f"contract_checks: OK ({args.env}, source audit clean, 120 synthetic observations)")


if __name__ == "__main__":
    main()
