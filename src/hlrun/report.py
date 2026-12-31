"""Regenerable summary.csv, Markdown audit report and zero-dependency HTML dashboard."""

from __future__ import annotations

import csv
import html
import json
from pathlib import Path
from typing import Any

from .ledger import Ledger
from .versioning import PolicyRepo

CSV_FIELDS = [
    "run_id", "policy_version", "parent_run_id", "change_type", "accepted", "status",
    "split", "score_mean", "score_std", "score_worst", "score_best", "success_rate",
    "timeout_rate", "tests_passed", "complexity_score", "loc", "environment_steps",
    "cost_usd", "rejection_reason", "hypothesis",
]


def _svg_chart(accepted_runs: list[dict[str, Any]], all_dev_runs: list[dict[str, Any]]) -> str:
    pts = [(i, float(r["score_mean"])) for i, r in enumerate(accepted_runs) if r.get("score_mean") is not None]
    all_vals = [float(r["score_mean"]) for r in all_dev_runs if r.get("score_mean") is not None]
    if not pts or not all_vals:
        return "<p>No dev evaluations yet.</p>"
    w, h, pad_l, pad_t, pad_r, pad_b = 820, 300, 58, 24, 24, 42
    vmin = min(0.0, min(all_vals))
    vmax = max(all_vals) * 1.08 + 1.0
    span = max(1.0, vmax - vmin)
    plot_w, plot_h = w - pad_l - pad_r, h - pad_t - pad_b

    def y(v: float) -> float:
        return pad_t + plot_h - (v - vmin) / span * plot_h

    x_step = plot_w / max(1, len(accepted_runs) - 1)
    poly = " ".join(f"{pad_l + i * x_step:.1f},{y(v):.1f}" for i, v in pts)
    circles = []
    labels = []
    for i, r in enumerate(accepted_runs):
        if r.get("score_mean") is None:
            continue
        cx, cy = pad_l + i * x_step, y(float(r["score_mean"]))
        circles.append(f'<circle cx="{cx:.1f}" cy="{cy:.1f}" r="4.5" fill="#2563eb"/>')
        labels.append(f'<text x="{cx:.1f}" y="{h - 14}" text-anchor="middle" font-size="11" fill="#475569">{html.escape(r.get("policy_version") or "")}</text>')
    grid = []
    for frac in (0.0, 0.25, 0.5, 0.75, 1.0):
        val = vmin + span * frac
        gy = y(val)
        grid.append(f'<line x1="{pad_l}" y1="{gy:.1f}" x2="{w - pad_r}" y2="{gy:.1f}" stroke="#e2e8f0"/>')
        grid.append(f'<text x="{pad_l - 8}" y="{gy + 4:.1f}" text-anchor="end" font-size="10" fill="#64748b">{val:.0f}</text>')
    return (
        f'<svg viewBox="0 0 {w} {h}" width="100%" role="img" aria-label="Accepted dev score curve">'
        + "".join(grid)
        + f'<polyline points="{poly}" fill="none" stroke="#2563eb" stroke-width="2.5"/>'
        + "".join(circles)
        + "".join(labels)
        + "</svg>"
    )


def write_reports(exp_dir: str | Path) -> dict[str, str]:
    exp_dir = Path(exp_dir).resolve()
    ledger = Ledger(exp_dir)
    repo = PolicyRepo(exp_dir / "policy")
    manifest = json.loads((exp_dir / "manifest.json").read_text(encoding="utf-8"))
    runs = ledger.list_runs(100000)

    csv_path = exp_dir / "summary.csv"
    with csv_path.open("w", newline="", encoding="utf-8") as fh:
        writer = csv.DictWriter(fh, fieldnames=CSV_FIELDS, extrasaction="ignore")
        writer.writeheader()
        for r in runs:
            row = dict(r)
            row["hypothesis"] = (row.get("hypothesis") or "").replace("\n", " ")[:300]
            row["rejection_reason"] = (row.get("rejection_reason") or "")[:300]
            writer.writerow(row)

    accepted = [r for r in runs if r.get("accepted") and r.get("split") == "dev" and r.get("score_mean") is not None]
    dev_runs = [r for r in runs if r.get("split") == "dev"]
    champion_version = ledger.get_meta("champion_version", "v1")
    total_steps = ledger.total_environment_steps()
    best_row = ledger.get_run(ledger.get_meta("best_run_id", ""))
    base_row = next((r for r in runs if r["change_type"] == "baseline"), None)

    md_lines = [
        f"# Experiment Report — {manifest['experiment_id']}",
        "",
        f"- Environment: `{manifest['environment']}` | max_steps: `{manifest['max_steps']}` | platform fingerprint: `{manifest['platform_fingerprint']}`",
        f"- Champion version: **{champion_version}** | baseline v1 mean: `{base_row['score_mean'] if base_row else 'n/a'}` | champion dev mean: `{best_row['score_mean'] if best_row else 'n/a'}`",
        f"- Cumulative environment steps (including sealed gates and probes): **{total_steps}** | API cost recorded: `${ledger.total_api_cost_usd():.4f}`",
        f"- Rejected/failed attempts preserved: **{len([r for r in runs if not r['accepted'] and r['change_type'] != 'operator_eval'])}** (never deleted from `trials.jsonl`)",
        "",
        "## Version history (operator view)",
        "",
        "| Version | Change type | Accepted | Dev mean ± std | Dev worst | Success rate | Complexity | Failure reasons | Hypothesis / reason |",
        "|---|---|---|---|---|---|---|---|---|",
    ]
    for r in runs:
        reason = (r.get("hypothesis") or r.get("rejection_reason") or "").replace("|", "/").replace("\n", " ")[:110]
        mean_str = f"{r['score_mean']:.1f} ± {r['score_std']:.1f}" if r.get("score_mean") is not None else "—"
        md_lines.append(
            f"| {r['policy_version']} | {r['change_type']} | {'yes' if r['accepted'] else 'no'} | {mean_str} | "
            f"{r['score_worst'] if r.get('score_worst') is not None else '—'} | {r['success_rate'] if r.get('success_rate') is not None else '—'} | "
            f"{r.get('complexity_score') if r.get('complexity_score') is not None else '—'} | `{json.dumps(r.get('failure_reasons', {}))}` | {reason} |"
        )
    md_path = exp_dir / "report.md"
    md_path.write_text("\n".join(md_lines) + "\n", encoding="utf-8")

    # Standalone HTML dashboard (relative links to replays and diffs work over file:// or HTTP).
    rows_html = []
    for r in runs:
        run_rel = Path(r["run_dir"]).relative_to(exp_dir).as_posix() if r.get("run_dir") else ""
        exp_file = Path(r["experiment_json"])
        replay_links = []
        if exp_file.exists():
            data = json.loads(exp_file.read_text(encoding="utf-8"))
            for ep in data.get("episodes", [])[:4]:
                if ep.get("replay_html"):
                    p = Path(ep["replay_html"])
                    rel = p.relative_to(exp_dir).as_posix() if exp_dir in p.parents else str(p)
                    replay_links.append(f'<a href="{html.escape(rel)}" target="_blank">seed {ep["seed"]}</a>')
        diff_html = ""
        parent = ledger.get_run(r["parent_run_id"]) if r.get("parent_run_id") else None
        if r.get("accepted") and r["change_type"] != "baseline" and parent and exp_file.exists():
            try:
                ca = repo.resolve_commit(parent["git_commit"])
                cb = repo.resolve_commit(r["git_commit"])
                diff_txt = html.escape(repo.diff(ca, cb))
                diff_html = f'<details><summary>diff vs {html.escape(parent["policy_version"] or "parent")}</summary><pre>{diff_txt}</pre></details>'
            except Exception:
                pass
        status_cls = "ok" if r["accepted"] else ("muted" if r["change_type"] == "operator_eval" else "bad")
        score_txt = f"{r['score_mean']:.1f} ± {r['score_std']:.1f}" if r.get("score_mean") is not None else "—"
        rows_html.append(
            f"<tr><td><strong>{html.escape(r['policy_version'] or '')}</strong><br><small>{html.escape(r['run_id'])}</small></td>"
            f"<td>{html.escape(r['change_type'])}</td>"
            f"<td class='{status_cls}'>{'accepted' if r['accepted'] else ('info' if r['change_type'] == 'operator_eval' else 'rejected')}</td>"
            f"<td>{score_txt}<br><small>worst {r.get('score_worst')}</small></td>"
            f"<td>{r.get('success_rate')}</td><td>{r.get('complexity_score')}</td>"
            f"<td><code>{html.escape(json.dumps(r.get('failure_reasons', {})))}</code></td>"
            f"<td>{html.escape((r.get('hypothesis') or r.get('rejection_reason') or ''))[:240]}{diff_html}</td>"
            f"<td>{' '.join(replay_links) or (f'<a href={chr(34)}{run_rel}/decision.json{chr(34)} target=_blank>decision</a>')}</td></tr>"
        )

    html_doc = f"""<!doctype html>
<html lang="zh-CN"><head><meta charset="utf-8"><title>HLRun · {html.escape(manifest['experiment_id'])}</title>
<style>
body{{font:14px/1.5 system-ui,-apple-system,sans-serif;margin:0;background:#f8fafc;color:#0f172a}}
main{{max-width:1240px;margin:0 auto;padding:28px}}
.card{{background:white;border:1px solid #e2e8f0;border-radius:12px;padding:20px;margin-bottom:20px;box-shadow:0 1px 2px #0001}}
h1{{margin:0 0 6px}}h2{{margin-top:0;font-size:18px}}.grid{{display:grid;grid-template-columns:repeat(4,1fr);gap:14px}}
.metric{{background:#f1f5f9;padding:12px;border-radius:8px}}.metric b{{display:block;font-size:22px}}
table{{border-collapse:collapse;width:100%;font-size:12.5px}}th,td{{border-bottom:1px solid #e2e8f0;padding:8px;text-align:left;vertical-align:top}}
th{{background:#f1f5f9;position:sticky;top:0}}.ok{{color:#15803d;font-weight:600}}.bad{{color:#b91c1c}}.muted{{color:#64748b}}
pre{{background:#0f172a;color:#e2e8f0;padding:10px;border-radius:6px;max-width:560px;overflow:auto;font-size:11px}}
a{{color:#2563eb;text-decoration:none;margin-right:6px}}code{{font-size:11px}}
</style></head><body><main>
<h1>HLRun 启发式系统进化看板</h1>
<div class="muted">Experiment: {html.escape(manifest['experiment_id'])} · env={html.escape(manifest['environment'])} · champion={html.escape(str(champion_version))} · ledger={html.escape(str(ledger.jsonl_path))}</div>
<br>
<div class="card grid">
<div class="metric">Champion dev mean<b>{best_row['score_mean'] if best_row else 'n/a'}</b>基线 v1: {base_row['score_mean'] if base_row else 'n/a'}</div>
<div class="metric">Dev 成功率 / 均方差<b>{(str(best_row['success_rate']) if best_row else 'n/a')} / {(str(best_row['score_std']) if best_row else 'n/a')}</b></div>
<div class="metric">累计环境步数（含留出与probe）<b>{total_steps:,}</b>预算 {manifest['budgets'].get('max_env_steps', '∞')}</div>
<div class="metric">试验总数 / 采纳数<b>{len(runs)} / {len([r for r in runs if r['accepted']])}</b>失败尝试永久留档</div>
</div>
<div class="card"><h2>Champion 版本得分曲线（仅 dev 固定种子；holdout 不回流 Agent）</h2>{_svg_chart(accepted, dev_runs)}</div>
<div class="card"><h2>候选提案、门禁结果、代码差异与失败回放</h2>
<table><thead><tr><th>版本</th><th>类型</th><th>门禁</th><th>Dev mean/std</th><th>成功率</th><th>复杂度</th><th>失败分类</th><th>假设 / 拒绝原因</th><th>回放 / 记录</th></tr></thead>
<tbody>{''.join(rows_html)}</tbody></table></div>
</main></body></html>"""
    html_path = exp_dir / "report.html"
    html_path.write_text(html_doc, encoding="utf-8")
    return {"report_html": str(html_path), "report_md": str(md_path), "summary_csv": str(csv_path)}
