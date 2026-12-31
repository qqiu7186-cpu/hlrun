"""Run an agent-written diagnostic probe script inside the sandbox.

Executed with the policy snapshot directory on sys.path. Writes a JSON summary
line `HLPROBE_RESULT {...}` (optional, e.g. `{"env_steps": 123}`) to stdout.
"""

from __future__ import annotations

import argparse
import json
import runpy
import sys
import traceback
from pathlib import Path


def main() -> None:
    parser = argparse.ArgumentParser()
    parser.add_argument("--src-root", required=True)
    parser.add_argument("--policy-dir", required=True)
    parser.add_argument("--env", default="breakout")
    parser.add_argument("--script", required=True)
    parser.add_argument("--output", required=True)
    args = parser.parse_args()

    sys.path.insert(0, args.src_root)
    sys.path.insert(0, args.policy_dir)
    script_path = Path(args.policy_dir) / args.script
    if not script_path.resolve().is_relative_to(Path(args.policy_dir).resolve()):
        raise ValueError("Probe script path escapes policy directory")
    info = {
        "script": args.script,
        "ok": True,
        "env_steps": 0,
        "returncode": 0,
    }
    try:
        namespace = runpy.run_path(str(script_path), run_name="__main__")
        # Allow probe scripts to declare HLPROBE_ENV_STEPS so sample budgets stay honest
        for k in ("HLPROBE_ENV_STEPS",):
            if k in namespace and isinstance(namespace[k], int):
                info["env_steps"] = max(0, namespace[k])
    except SystemExit as exc:
        code = int(exc.code or 0) if isinstance(exc.code, (int, type(None))) else 1
        info["returncode"] = code
        if code != 0:
            info["ok"] = False
    except Exception as exc:
        info["ok"] = False
        info["returncode"] = 1
        info["error"] = f"{type(exc).__name__}: {exc}"
        traceback.print_exc()
    Path(args.output).write_text(json.dumps(info, ensure_ascii=False), encoding="utf-8")
    if not info["ok"]:
        sys.exit(1)


if __name__ == "__main__":
    main()
