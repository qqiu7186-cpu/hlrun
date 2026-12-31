from __future__ import annotations

from pathlib import Path
from typing import Any


def _parse_scalar(value: str) -> Any:
    value = value.strip()
    if not value:
        return ""
    if (value.startswith('"') and value.endswith('"')) or (value.startswith("'") and value.endswith("'")):
        return value[1:-1]
    lowered = value.lower()
    if lowered in ("true", "yes"):
        return True
    if lowered in ("false", "no"):
        return False
    if lowered in ("null", "none"):
        return None
    try:
        return int(value)
    except ValueError:
        pass
    try:
        return float(value)
    except ValueError:
        return value


def load_simple_yaml(path: str | Path) -> dict[str, Any]:
    """Load flat `key: value` YAML without requiring PyYAML."""
    result: dict[str, Any] = {}
    for raw_line in Path(path).read_text(encoding="utf-8").splitlines():
        line = raw_line.strip()
        if not line or line.startswith("#"):
            continue
        # Strip trailing comments only when preceded by whitespace.
        if " #" in line:
            line = line.split(" #", 1)[0].rstrip()
        if ":" not in line:
            raise ValueError(f"Invalid config line (expected key: value): {raw_line}")
        key, value = line.split(":", 1)
        result[key.strip()] = _parse_scalar(value)
    return result
