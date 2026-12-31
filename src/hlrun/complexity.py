from __future__ import annotations

import ast
import hashlib
from pathlib import Path

# AST node types that introduce an independent branch or loop.
_BRANCH_NODES = (
    ast.If, ast.IfExp, ast.For, ast.AsyncFor, ast.While,
    ast.Try, ast.ExceptHandler, ast.BoolOp, ast.Match,
)


def _max_nesting(node: ast.AST, depth: int = 0) -> int:
    best = depth
    for child in ast.iter_child_nodes(node):
        next_depth = depth + 1 if isinstance(child, (ast.If, ast.For, ast.While, ast.Try, ast.With, ast.FunctionDef, ast.ClassDef)) else depth
        best = max(best, _max_nesting(child, next_depth))
    return best


def analyze_python_source(source: str) -> dict:
    tree = ast.parse(source)
    lines = source.splitlines()
    loc = sum(1 for line in lines if line.strip() and not line.strip().startswith("#"))
    cc = 1 + sum(1 for node in ast.walk(tree) if isinstance(node, _BRANCH_NODES))
    # Branching inside boolean expressions adds decision points.
    cc += sum(len(n.values) - 1 for n in ast.walk(tree) if isinstance(n, ast.BoolOp))
    nesting = _max_nesting(tree)
    return {
        "loc": loc,
        "cyclomatic_complexity": cc,
        "max_nesting_depth": nesting,
        "functions": sum(1 for n in ast.walk(tree) if isinstance(n, ast.FunctionDef)),
    }


def analyze_policy(policy_dir: str | Path) -> dict:
    policy_dir = Path(policy_dir)
    total_loc = 0
    total_cc = 0
    max_nesting = 0
    files = 0
    total_bytes = 0
    digest = hashlib.sha256()
    per_file = {}
    test_loc = 0
    for path in sorted(policy_dir.rglob("*.py")):
        if ".git" in path.parts or "__pycache__" in path.parts:
            continue
        rel = path.relative_to(policy_dir).as_posix()
        text = path.read_text(encoding="utf-8")
        try:
            stats = analyze_python_source(text)
        except SyntaxError as exc:
            stats = {"loc": 0, "cyclomatic_complexity": 999, "max_nesting_depth": 99, "functions": 0, "syntax_error": str(exc)}
        per_file[rel] = stats
        # Never penalize regression tests in the anti-bloat complexity score.
        if rel.startswith("tests/"):
            test_loc += stats["loc"]
            continue
        files += 1
        total_loc += stats["loc"]
        total_cc += stats["cyclomatic_complexity"]
        max_nesting = max(max_nesting, stats["max_nesting_depth"])
        raw = path.read_bytes()
        total_bytes += len(raw)
        digest.update(rel.encode("utf-8") + b"\0" + raw + b"\0")
    cfg_path = policy_dir / "config.yaml"
    if cfg_path.exists():
        raw_cfg = cfg_path.read_bytes()
        total_bytes += len(raw_cfg)
        digest.update(b"config.yaml\0" + raw_cfg + b"\0")
    # A bounded heuristic index: penalizes sprawl and deep nested patches.
    complexity_score = round(total_cc * 0.5 + max_nesting * 2.0 + total_loc * 0.02, 3)
    return {
        "files": files,
        "loc": total_loc,
        "test_loc": test_loc,
        "cyclomatic_complexity": total_cc,
        "max_nesting_depth": max_nesting,
        "total_bytes": total_bytes,
        "complexity_score": complexity_score,
        "source_hash": digest.hexdigest()[:16],
        "per_file": per_file,
    }
