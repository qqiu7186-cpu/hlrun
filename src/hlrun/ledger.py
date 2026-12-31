"""Append-only JSONL audit trail plus a queryable SQLite materialized view."""

from __future__ import annotations

import json
import sqlite3
from contextlib import contextmanager
from datetime import datetime, timezone
from pathlib import Path
from typing import Any


def utc_now_iso() -> str:
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


class Ledger:
    """Single-writer experiment ledger.

    `trials.jsonl` is strictly append-only: failed proposals, rejected gates and
    policy crashes are recorded forever and never edited or deleted. SQLite
    mirrors the latest materialized status for fast queries and UI listing.
    """

    def __init__(self, root: str | Path):
        self.root = Path(root)
        self.root.mkdir(parents=True, exist_ok=True)
        self.db_path = self.root / "ledger.sqlite"
        self.jsonl_path = self.root / "trials.jsonl"
        self._init_db()
        self._ensure_columns()

    def _connect(self) -> sqlite3.Connection:
        conn = sqlite3.connect(self.db_path, timeout=30)
        conn.row_factory = sqlite3.Row
        return conn

    @contextmanager
    def _db(self):
        conn = self._connect()
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def _init_db(self) -> None:
        with self._db() as conn:
            conn.executescript(
                """
                PRAGMA journal_mode=WAL;
                CREATE TABLE IF NOT EXISTS meta (
                    key TEXT PRIMARY KEY,
                    value TEXT NOT NULL
                );
                CREATE TABLE IF NOT EXISTS counters (
                    name TEXT PRIMARY KEY,
                    value INTEGER NOT NULL
                );
                CREATE TABLE IF NOT EXISTS runs (
                    run_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    event_seq INTEGER NOT NULL,
                    parent_run_id TEXT,
                    policy_version TEXT,
                    git_commit TEXT,
                    diff_identifier TEXT,
                    change_type TEXT NOT NULL,
                    status TEXT NOT NULL,
                    accepted INTEGER NOT NULL DEFAULT 0,
                    split TEXT NOT NULL,
                    seeds_json TEXT NOT NULL,
                    score_mean REAL,
                    score_std REAL,
                    score_worst REAL,
                    score_best REAL,
                    success_rate REAL,
                    timeout_rate REAL,
                    illegal_actions INTEGER,
                    environment_steps INTEGER,
                    wall_clock_seconds REAL,
                    tests_passed INTEGER,
                    failure_reasons_json TEXT,
                    complexity_score REAL,
                    loc INTEGER,
                    diagnosis TEXT,
                    hypothesis TEXT,
                    rejection_reason TEXT,
                    run_dir TEXT,
                    experiment_json TEXT,
                    proposal_json TEXT,
                    holdout_json TEXT,
                    cost_usd REAL NOT NULL DEFAULT 0,
                    kpis_json TEXT,
                    constraint_violations_json TEXT,
                    fitness REAL
                );
                CREATE TABLE IF NOT EXISTS holdout_runs (
                    run_id TEXT PRIMARY KEY,
                    created_at TEXT NOT NULL,
                    split TEXT NOT NULL,
                    seeds_json TEXT NOT NULL,
                    score_mean REAL,
                    score_std REAL,
                    score_worst REAL,
                    success_rate REAL,
                    timeout_rate REAL,
                    environment_steps INTEGER NOT NULL DEFAULT 0,
                    failure_reasons_json TEXT,
                    experiment_json TEXT
                );
                CREATE INDEX IF NOT EXISTS idx_runs_status ON runs(status);
                CREATE INDEX IF NOT EXISTS idx_runs_commit ON runs(git_commit);
                CREATE TABLE IF NOT EXISTS lineage (
                    parent_run_id TEXT NOT NULL,
                    child_run_id TEXT NOT NULL,
                    relation TEXT NOT NULL,
                    PRIMARY KEY (parent_run_id, child_run_id, relation)
                );
                """
            )

    def _ensure_columns(self) -> None:
        with self._db() as conn:
            cols = {r["name"] for r in conn.execute("PRAGMA table_info(runs)").fetchall()}
            if "kpis_json" not in cols:
                conn.execute("ALTER TABLE runs ADD COLUMN kpis_json TEXT")
            if "constraint_violations_json" not in cols:
                conn.execute("ALTER TABLE runs ADD COLUMN constraint_violations_json TEXT")
            if "fitness" not in cols:
                conn.execute("ALTER TABLE runs ADD COLUMN fitness REAL")

    def next_run_id(self) -> str:
        with self._db() as conn:
            conn.execute("INSERT INTO counters(name, value) VALUES('run', 1) ON CONFLICT(name) DO UPDATE SET value=value+1")
            row = conn.execute("SELECT value FROM counters WHERE name='run'").fetchone()
            return f"r{int(row['value']):04d}"

    def set_meta(self, key: str, value: Any) -> None:
        with self._db() as conn:
            conn.execute(
                "INSERT INTO meta(key, value) VALUES(?, ?) ON CONFLICT(key) DO UPDATE SET value=excluded.value",
                (key, json.dumps(value, ensure_ascii=False)),
            )

    def get_meta(self, key: str, default: Any = None) -> Any:
        with self._db() as conn:
            row = conn.execute("SELECT value FROM meta WHERE key=?", (key,)).fetchone()
        return json.loads(row["value"]) if row else default

    def _next_seq(self) -> int:
        with self._db() as conn:
            row = conn.execute("SELECT COALESCE(MAX(event_seq), 0) + 1 AS n FROM runs").fetchone()
            return int(row["n"])

    def append_event(self, event: str, payload: dict[str, Any]) -> dict[str, Any]:
        record = {"event": event, "timestamp": utc_now_iso(), **payload}
        with self.jsonl_path.open("a", encoding="utf-8") as handle:
            handle.write(json.dumps(record, ensure_ascii=False, sort_keys=True) + "\n")
            handle.flush()
        return record

    def record_run(self, run: dict[str, Any], decision: dict[str, Any] | None = None) -> None:
        """Record an evaluation attempt (append-only JSONL + SQLite row)."""
        seq = self._next_seq()
        run_row = {
            "run_id": run["run_id"],
            "created_at": utc_now_iso(),
            "event_seq": seq,
            "parent_run_id": run.get("parent_run_id"),
            "policy_version": run.get("policy_version", run.get("run_id")),
            "git_commit": run.get("commit", "uncommitted"),
            "diff_identifier": run.get("diff_identifier"),
            "change_type": run.get("change_type", "structural"),
            "status": run.get("status", "evaluated"),
            "accepted": 1 if run.get("accepted") else 0,
            "split": run.get("split", "dev"),
            "seeds_json": json.dumps(run.get("seeds", [])),
            "score_mean": run.get("score_mean"),
            "score_std": run.get("score_std"),
            "score_worst": run.get("score_worst"),
            "score_best": run.get("score_best"),
            "success_rate": run.get("success_rate"),
            "timeout_rate": run.get("timeout_rate"),
            "illegal_actions": run.get("illegal_actions"),
            "environment_steps": run.get("environment_steps", sum(ep.get("steps", 0) for ep in run.get("episodes", []))),
            "wall_clock_seconds": run.get("duration_sec"),
            "tests_passed": None if run.get("tests_passed") is None else int(bool(run.get("tests_passed"))),
            "failure_reasons_json": json.dumps(run.get("failure_reasons", {})),
            "complexity_score": run.get("complexity_score"),
            "loc": run.get("loc"),
            "diagnosis": run.get("diagnosis", ""),
            "hypothesis": run.get("hypothesis", ""),
            "rejection_reason": run.get("rejection_reason"),
            "run_dir": run.get("run_dir", ""),
            "experiment_json": run.get("experiment_json", ""),
            "proposal_json": json.dumps(run.get("proposal", {}), ensure_ascii=False),
            "holdout_json": json.dumps(run.get("holdout", {}), ensure_ascii=False) if run.get("holdout") else None,
            "cost_usd": float(run.get("cost_usd", 0.0) or 0.0),
            "kpis_json": json.dumps(run.get("kpis", {}), ensure_ascii=False) if run.get("kpis") else None,
            "constraint_violations_json": json.dumps(run.get("constraint_violations", []), ensure_ascii=False) if run.get("constraint_violations") else None,
            "fitness": run.get("fitness"),
        }
        with self._db() as conn:
            columns = ", ".join(run_row.keys())
            placeholders = ", ".join("?" for _ in run_row)
            conn.execute(f"INSERT OR REPLACE INTO runs ({columns}) VALUES ({placeholders})", tuple(run_row.values()))
            if run.get("parent_run_id"):
                conn.execute(
                    "INSERT OR IGNORE INTO lineage(parent_run_id, child_run_id, relation) VALUES(?, ?, ?)",
                    (run["parent_run_id"], run["run_id"], "proposed_from"),
                )

        ledger_entry = {
            "run_id": run["run_id"],
            "parent_run_id": run.get("parent_run_id"),
            "policy_version": run.get("policy_version"),
            "git_commit": run_row["git_commit"],
            "diff_identifier": run_row["diff_identifier"],
            "change_type": run_row["change_type"],
            "pass_fail": "pass" if run.get("tests_passed") and not run.get("rejection_reason") else "fail",
            "evaluation": {
                "split": run_row["split"],
                "seeds": run.get("seeds", []),
                "score_stats": {
                    "mean": run.get("score_mean"),
                    "std": run.get("score_std"),
                    "min": run.get("score_worst"),
                    "max": run.get("score_best"),
                },
                "success_rate": run.get("success_rate"),
                "timeout_rate": run.get("timeout_rate"),
                "failure_reasons": run.get("failure_reasons", {}),
                "kpis": run.get("kpis", {}),
                "fitness": run.get("fitness"),
                "environment_steps": run_row["environment_steps"],
            },
            "wall_clock_seconds": run_row["wall_clock_seconds"],
            "tests_passed": run.get("tests_passed"),
            "complexity": {
                "score": run.get("complexity_score"),
                "loc": run.get("loc"),
            },
            "change_summary": run.get("change_summary", run.get("diagnosis", "")),
            "failure_analysis": run.get("diagnosis", ""),
            "next_hypothesis": run.get("hypothesis", ""),
            "status": run_row["status"],
            "rejection_reason": run.get("rejection_reason"),
        }
        self.append_event("trial", ledger_entry)
        if decision is not None:
            self.record_decision(run["run_id"], decision)

    def record_decision(self, run_id: str, decision: dict[str, Any]) -> None:
        accepted = bool(decision.get("accepted"))
        version = decision.get("version_tag")
        commit = decision.get("commit")
        with self._db() as conn:
            conn.execute(
                "UPDATE runs SET accepted=?, status=?, policy_version=COALESCE(?, policy_version), git_commit=COALESCE(?, git_commit) WHERE run_id=?",
                (1 if accepted else 0, "accepted" if accepted else "rejected", version, commit, run_id),
            )
        self.append_event(
            "decision",
            {
                "run_id": run_id,
                "accepted": accepted,
                "version_tag": version,
                "git_commit": commit,
                "reason": decision.get("reason", ""),
            },
        )

    def get_run(self, run_id: str) -> dict[str, Any] | None:
        with self._db() as conn:
            row = conn.execute("SELECT * FROM runs WHERE run_id=?", (run_id,)).fetchone()
        return self._row_to_dict(row) if row else None

    def resolve_run(self, ref: str) -> dict[str, Any] | None:
        """Resolve run_id, vN tag, git hash prefix, or 'latest'/'best'."""
        if ref in ("latest", "best", "current"):
            best = self.get_meta("best_run_id")
            if ref != "latest" and best:
                found = self.get_run(best)
                if found:
                    return found
            row = None
            with self._db() as conn:
                row = conn.execute("SELECT * FROM runs WHERE accepted=1 ORDER BY event_seq DESC LIMIT 1").fetchone()
                if not row:
                    row = conn.execute("SELECT * FROM runs ORDER BY event_seq DESC LIMIT 1").fetchone()
            return self._row_to_dict(row) if row else None
        direct = self.get_run(ref)
        if direct:
            return direct
        with self._db() as conn:
            row = conn.execute(
                "SELECT * FROM runs WHERE policy_version=? OR git_commit LIKE ? ORDER BY event_seq DESC LIMIT 1",
                (ref, f"{ref}%"),
            ).fetchone()
        return self._row_to_dict(row) if row else None

    def list_runs(self, limit: int = 100) -> list[dict[str, Any]]:
        with self._db() as conn:
            rows = conn.execute("SELECT * FROM runs ORDER BY event_seq ASC LIMIT ?", (limit,)).fetchall()
        return [self._row_to_dict(r) for r in rows]

    def dead_ends(self, limit: int = 6) -> list[dict[str, Any]]:
        with self._db() as conn:
            rows = conn.execute(
                "SELECT run_id, policy_version, change_type, rejection_reason, failure_reasons_json, diagnosis, hypothesis, proposal_json "
                "FROM runs WHERE accepted=0 AND split NOT IN ('holdout','audit') AND rejection_reason IS NOT NULL ORDER BY event_seq DESC LIMIT ?",
                (limit,),
            ).fetchall()
        result = []
        for r in rows:
            proposal = json.loads(r["proposal_json"] or "{}")
            result.append(
                {
                    "run_id": r["run_id"],
                    "signature": proposal.get("signature", ""),
                    "rejection_reason": r["rejection_reason"],
                    "failure_reasons": json.loads(r["failure_reasons_json"] or "{}"),
                    "hypothesis": (r["hypothesis"] or "")[:300],
                    "feedback": (proposal.get("feedback", ""))[:600],
                }
            )
        return result

    def record_holdout(self, run_id: str, split: str, result: dict[str, Any]) -> None:
        """Persist sealed holdout/audit metrics outside the agent-visible JSONL journal."""
        steps = sum(int(ep.get("steps", 0)) for ep in result.get("episodes", []))
        with self._db() as conn:
            conn.execute(
                "INSERT OR REPLACE INTO holdout_runs VALUES(?,?,?,?,?,?,?,?,?,?,?,?)",
                (
                    run_id, utc_now_iso(), split, json.dumps(result.get("seeds", [])),
                    result.get("score_mean"), result.get("score_std"), result.get("score_worst"),
                    result.get("success_rate"), result.get("timeout_rate"), steps,
                    json.dumps(result.get("failure_reasons", {})), result.get("_experiment_path", ""),
                ),
            )

    def get_holdout(self, run_id: str) -> dict[str, Any] | None:
        with self._db() as conn:
            row = conn.execute("SELECT * FROM holdout_runs WHERE run_id=?", (run_id,)).fetchone()
        if not row:
            return None
        d = dict(row)
        d["seeds"] = json.loads(d.pop("seeds_json"))
        d["failure_reasons"] = json.loads(d.pop("failure_reasons_json") or "{}")
        return d

    def total_environment_steps(self) -> int:
        with self._db() as conn:
            r1 = conn.execute("SELECT COALESCE(SUM(environment_steps), 0) AS s FROM runs").fetchone()["s"]
            r2 = conn.execute("SELECT COALESCE(SUM(environment_steps), 0) AS s FROM holdout_runs").fetchone()["s"]
        return int(r1) + int(r2)

    def total_api_cost_usd(self) -> float:
        with self._db() as conn:
            row = conn.execute("SELECT COALESCE(SUM(cost_usd), 0.0) AS c FROM runs").fetchone()
        return float(row["c"])

    def journal_tail(self, max_chars: int = 8000) -> str:
        if not self.jsonl_path.exists():
            return ""
        safe_lines = []
        for line in self.jsonl_path.read_text(encoding="utf-8").splitlines():
            try:
                obj = json.loads(line)
            except json.JSONDecodeError:
                continue
            if obj.get("event") == "trial" and (obj.get("evaluation") or {}).get("split") in ("holdout", "audit"):
                continue
            safe_lines.append(line)
        text = "\n".join(safe_lines) + ("\n" if safe_lines else "")
        if len(text) <= max_chars:
            return text
        cut = text[-max_chars:]
        newline = cut.find("\n")
        return cut[newline + 1 :] if newline >= 0 else cut

    @staticmethod
    def _row_to_dict(row: sqlite3.Row) -> dict[str, Any]:
        d = dict(row)
        d["seeds"] = json.loads(d.pop("seeds_json") or "[]")
        d["failure_reasons"] = json.loads(d.pop("failure_reasons_json") or "{}")
        d["proposal"] = json.loads(d.pop("proposal_json") or "{}")
        d["holdout"] = {}
        d["kpis"] = json.loads(d.get("kpis_json") or "{}")
        d["constraint_violations"] = json.loads(d.get("constraint_violations_json") or "[]")
        d["accepted"] = bool(d["accepted"])
        d["tests_passed"] = None if d["tests_passed"] is None else bool(d["tests_passed"])
        return d
