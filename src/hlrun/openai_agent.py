"""Built-in OpenAI-compatible LLM Coding Agent (zero external runtime dependencies).

Connects HLRun directly to DeepSeek, OpenAI, Moonshot, Qwen/DashScope, vLLM, Ollama
or any /chat/completions endpoint. The model edits Heuristic System files and
returns file contents; the platform itself validates allowlists, writes files
and computes exact changed_files — eliminating mismatched file-list failures.

Includes bounded test-repair attempts and token/cost tracking per proposal.
"""

from __future__ import annotations

import json
import os
import re
import subprocess
import sys
import time
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any

from .agent import AgentCancelled, AgentClient, StructuredChange, extract_json_object
from .contract_checks import audit_policy_sources
from .versioning import is_path_allowed

ALLOWED_WRITE_SUFFIXES = {".py", ".yaml", ".yml", ".md"}

DEFAULT_PRICING = {
    # (input_per_1m, output_per_1m) USD defaults for common models; overridable
    "deepseek-chat": (0.28, 0.42),
    "deepseek-reasoner": (0.55, 2.19),
    "gpt-4o-mini": (0.15, 0.60),
    "gpt-4o": (2.50, 10.0),
    "qwen-plus": (0.80, 2.0),
}


class OpenAICompatAgent(AgentClient):
    """Direct LLM API adapter for Heuristic Learning."""

    def __init__(
        self,
        model: str = "deepseek-chat",
        base_url: str | None = None,
        api_key: str | None = None,
        api_key_env: str = "OPENAI_API_KEY",
        temperature: float = 0.4,
        max_tokens: int = 8000,
        timeout_sec: float = 300.0,
        max_tokens_per_run: int | None = None,
        input_price_per_1m: float | None = None,
        output_price_per_1m: float | None = None,
        max_test_repairs: int = 1,
    ):
        self.model = model
        # Standard convention: OPENAI_BASE_URL / DEEPSEEK_BASE_URL; append /chat/completions unless already full URL
        raw_base = (base_url or os.environ.get("OPENAI_BASE_URL") or os.environ.get("DEEPSEEK_BASE_URL") or "https://api.openai.com/v1").rstrip("/")
        self.endpoint = raw_base if raw_base.endswith("/chat/completions") else f"{raw_base}/chat/completions"
        key = api_key or os.environ.get(api_key_env) or (os.environ.get("DEEPSEEK_API_KEY") if "deepseek" in model else None) or (os.environ.get("OPENAI_API_KEY"))
        if not key:
            raise ValueError(
                f"No API key found for model '{model}'. Set {api_key_env} (or OPENAI_API_KEY / DEEPSEEK_API_KEY) "
                "in the server environment, or pass api_key."
            )
        self._api_key = key  # never written to logs, ledgers or evidence
        self.api_key_env = api_key_env
        self.temperature = temperature
        self.max_tokens = max_tokens
        self.timeout_sec = float(timeout_sec)
        self.max_tokens_per_run = max_tokens_per_run
        self.max_test_repairs = max(0, int(max_test_repairs))
        default_in, default_out = DEFAULT_PRICING.get(model, (1.0, 3.0))
        self.input_price = float(input_price_per_1m) if input_price_per_1m is not None else float(default_in)
        self.output_price = float(output_price_per_1m) if output_price_per_1m is not None else float(default_out)
        self.cancel_event = None
        self.tokens_used_this_run = 0
        self.cost_usd_this_run = 0.0

    def _call_chat(self, messages: list[dict[str, str]]) -> tuple[str, dict[str, Any]]:
        payload = {
            "model": self.model,
            "messages": messages,
            "temperature": self.temperature,
            "max_tokens": self.max_tokens,
        }
        data = json.dumps(payload).encode("utf-8")
        last_err = None
        for attempt in range(3):
            if self.cancel_event is not None and self.cancel_event.is_set():
                raise AgentCancelled("LLM call cancelled by operator")
            req = urllib.request.Request(
                self.endpoint,
                data=data,
                headers={
                    "Content-Type": "application/json",
                    "Authorization": f"Bearer {self._api_key}",
                },
                method="POST",
            )
            try:
                with urllib.request.urlopen(req, timeout=self.timeout_sec) as resp:
                    body = json.loads(resp.read().decode("utf-8"))
                content = body["choices"][0]["message"]["content"]
                usage = body.get("usage") or {}
                pt = int(usage.get("prompt_tokens", 0) or 0)
                ct = int(usage.get("completion_tokens", 0) or 0)
                self.tokens_used_this_run += pt + ct
                self.cost_usd_this_run += (pt * self.input_price + ct * self.output_price) / 1_000_000.0
                if self.max_tokens_per_run is not None and self.tokens_used_this_run > self.max_tokens_per_run:
                    raise RuntimeError(
                        f"LLM token budget exceeded for this job ({self.tokens_used_this_run} > {self.max_tokens_per_run})"
                    )
                return content, usage
            except urllib.error.HTTPError as exc:
                err_body = exc.read().decode("utf-8", errors="replace")[:600]
                last_err = RuntimeError(f"LLM API HTTP {exc.code}: {err_body}")
                if exc.code in (400, 401, 403, 404, 422):
                    raise last_err from exc
            except (urllib.error.URLError, TimeoutError, KeyError, json.JSONDecodeError) as exc:
                last_err = RuntimeError(f"LLM API call error: {type(exc).__name__}: {exc}")
            time.sleep(1.5 * (attempt + 1))
        raise last_err or RuntimeError("LLM API call failed")

    def _collect_writable_files(self, repo_path: Path) -> dict[str, str]:
        files: dict[str, str] = {}
        for p in sorted(repo_path.rglob("*")):
            if not p.is_file() or p.is_symlink():
                continue
            rel = p.relative_to(repo_path).as_posix()
            if ".git" in rel or "__pycache__" in rel:
                continue
            if is_path_allowed(rel) and (rel in ("memory.md", "config.yaml") or rel.endswith((".py", ".yaml"))):
                if p.stat().st_size < 64 * 1024:
                    files[rel] = p.read_text(encoding="utf-8")
        return files

    def _parse_files_and_meta(self, raw_text: str) -> tuple[dict[str, str], dict[str, Any]]:
        """Parse model output supporting either JSON {meta..., files:{...}} or file blocks."""
        # 1) Structured JSON format
        try:
            obj = extract_json_object(raw_text) if ("diagnosis" in raw_text or "hypothesis" in raw_text or "files" in raw_text) else json.loads(raw_text)
        except Exception:
            obj = None
        if isinstance(obj, dict) and isinstance(obj.get("files"), dict):
            out_files = {str(k): str(v) for k, v in obj["files"].items()}
            return out_files, obj

        # 2) Markdown block fallback: ```path\n...``` or ### FILE: path
        found: dict[str, str] = {}
        pattern = re.compile(
            r"(?:^|\n)\s*(?:#{2,4}\s*FILE:\s*|```)([A-Za-z0-9_./-]+\.(?:py|ya?ml|md))\s*\n(?:```[a-zA-Z]*\n)?(.*?)```",
            flags=re.DOTALL,
        )
        for m in pattern.finditer(raw_text):
            found[m.group(1).strip()] = m.group(2)
        if found:
            return found, {"diagnosis": "Files extracted from markdown blocks", "hypothesis": raw_text[-800:]}
        # 3) Whole JSON dict as direct {filename: content}
        try:
            direct = json.loads(raw_text)
            if isinstance(direct, dict) and all(isinstance(v, str) for v in direct.values()):
                return dict(direct), {}
        except Exception:
            pass
        raise ValueError(f"Could not parse files JSON from LLM response (length {len(raw_text)} chars)")

    def propose(self, evidence: dict[str, Any], repo_path: Path, branch_index: int = 0) -> StructuredChange:
        files_before = self._collect_writable_files(repo_path)
        env_info = evidence.get("environment") or {}
        contract = env_info.get("observation_contract", "")
        rules_text = "\n".join(f"- {r}" for r in (evidence.get("rules") or []))

        # Compact evidence copy without dumping raw base64 or huge strings
        evidence_for_prompt = json.dumps(evidence, ensure_ascii=False, indent=1)
        if len(evidence_for_prompt) > 90000:
            evidence_for_prompt = evidence_for_prompt[:90000] + "\n...[truncated]..."

        existing_code = "\n\n".join(
            f"--- FILE: {rel} ---\n{content}" for rel, content in files_before.items()
            if rel != "memory.md" or len(content) < 8000
        )

        system_prompt = (
            "你是一位资深启发式算法与系统控制专家（Coding Agent），面对任何领域（控制、调度、博弈、物流、工业优化等）都能通过证据推理迭代程序策略。\n"
            "你在执行翁家翌提出的 Heuristic Learning（HL）：不训练神经网络，而是通过阅读实验证据、轨迹、测试和约束，直接修改 Heuristic System（HS）的程序代码与记忆来提升泛化能力。\n"
            "请返回严格的 JSON 对象（不要任何多余文本），格式为：\n"
            '{"diagnosis":"...","hypothesis":"...","change_type":"structural|scalar|refactor","signature":"snake_case_id","expected_metric":"...","files":{"相对路径":"完整文件内容"}}。\n'
            "规则：files 字典里只需要放你本轮【修改或新建】的文件，内容必须是完整可运行源码（不是 diff 片段）；不要修改未变动的文件；如果只想做环境测量（change_type='probe'）可只写 tests/probe_<name>.py 和 memory.md。\n"
            f"动作契约：{contract}。策略绝不接收环境 seed，reset() 无参数。\n"
            "重要源码约束：tests/ 之外的策略 .py 禁止 import os/subprocess/socket/ctypes/urllib/pathlib/shutil 等系统/IO 模块，禁止调用 open()/eval()/exec()。允许 math, statistics, collections, random 等纯计算库。config.yaml 是扁平 key:value，列表存为逗号分隔字符串。\n"
            "硬约束规则：\n" + rules_text + "\n"
            "若 observation 含 action_space：type=discrete 时 act 返回 0..n-1 的整数，type=box 时 act 返回与 low/high 等长的浮点列表（向量在 observation['obs'] 中）。若环境使用 observation['actions'] 候选列表接口，act 返回值必须在返回前钳制到 0 <= idx < len(observation['actions'])（列表长度每步都在变，最小也是1）。务必更新或维护 memory.md，并针对你的改动补充/更新 tests/ 下的回归测试（不能删弱原有测试断言）。"
        )

        domain_ctx = evidence.get("domain_context") or ""
        domain_block = f"\n## 领域背景与动力学/业务知识（任务作者提供，请结合实验验证）\n{domain_ctx}\n" if domain_ctx else ""
        user_prompt = (
            f"当前环境：{env_info.get('name', 'unknown')}。当前分支序号：{branch_index}\n" + domain_block + "\n"
            f"## 证据包（指标、失败原因、业务 KPI、硬约束与历史记录）\n```json\n{evidence_for_prompt}\n```\n\n"
            f"## 当前策略仓库完整源码\n{existing_code}\n\n"
            "请基于证据提出一项最有价值的代码改动（若证据里有未尝试过的结构方向，优先改结构而不是只调参数），输出 JSON。"
        )
        messages = [{"role": "system", "content": system_prompt}, {"role": "user", "content": user_prompt}]

        raw, _ = self._call_chat(messages)
        parsed_files, meta = self._parse_files_and_meta(raw)

        # Apply and validate loop (syntax + source audit + tests with bounded repair)
        test_feedback = ""
        attempt = 0
        while True:
            files_now = self._collect_writable_files(repo_path)
            to_apply = dict(parsed_files)
            for rel in to_apply:
                if not is_path_allowed(rel):
                    raise ValueError(f"Model tried to edit disallowed path: {rel}")
            # Write files into worktree
            for rel, content in to_apply.items():
                target = repo_path / rel
                target.parent.mkdir(parents=True, exist_ok=True)
                target.write_text(content, encoding="utf-8")

            # Remove any files that model deleted? Disallow silent deletion unless file still exists
            files_after = self._collect_writable_files(repo_path)
            changed = sorted(
                rel for rel in set(files_before) | set(files_after)
                if files_before.get(rel) != files_after.get(rel)
            )
            test_feedback = self._quick_self_check(repo_path)
            if not test_feedback:
                break
            if attempt >= self.max_test_repairs:
                break
            attempt += 1
            repair_prompt = (
                f"你上一轮写的代码在本地单测或源码审计中失败了。请修正所有报错并保留核心假设（不要删除或放宽原有测试断言）。\n"
                f"报错输出（尾部）：\n```\n{test_feedback[-4000:]}\n```\n"
                "重新输出完整的 JSON（包含修正后的完整文件内容 files，格式同前，并保留 diagnosis/hypothesis 字段说明）。"
            )
            messages.extend([{"role": "assistant", "content": raw[:12000]}, {"role": "user", "content": repair_prompt}])
            raw, _ = self._call_chat(messages)
            parsed_files, meta2 = self._parse_files_and_meta(raw)
            meta = {**meta, **(meta2 or {})}

        proposal_change_type = str(meta.get("change_type", "structural")).strip().lower()
        if proposal_change_type not in ("structural", "scalar", "refactor", "probe"):
            proposal_change_type = "structural"
        signature = str(meta.get("signature") or f"api_{change_type}").strip()
        signature = re.sub(r"[^a-zA-Z0-9_\-]", "_", signature)[:64] or "api_proposal"

        files_for_report = sorted(set(files_before) | set(self._collect_writable_files(repo_path)))
        actual_changed = sorted(
            rel for rel in files_for_report
            if (self._read_safe(repo_path / rel)) != files_before.get(rel)
        )
        diagnosis = str(meta.get("diagnosis") or "LLM proposed code change").strip()[:3500]
        hypothesis = str(meta.get("hypothesis") or "Improve heuristic control logic from evidence").strip()[:3500]
        expected = str(meta.get("expected_metric") or "Improved target metric on dev seeds").strip()[:800]

        cost = self.cost_usd_this_run
        self.cost_usd_this_run = 0.0
        tokens_note = f" [tokens used across turns: {self.tokens_used_this_run}, est cost ${cost:.4f}]"
        self.tokens_used_this_run = 0

        return StructuredChange(
            diagnosis=diagnosis + tokens_note,
            hypothesis=hypothesis,
            change_type=proposal_change_type,
            signature=signature,
            expected_metric=expected,
            changed_files=actual_changed,
            cost_usd=cost,
            agent_stdout_tail=raw[-2500:],
        )

    @staticmethod
    def _read_safe(p: Path) -> str | None:
        return p.read_text(encoding="utf-8") if p.is_file() and not p.is_symlink() else None

    def _quick_self_check(self, repo_path: Path) -> str:
        # Syntax compile check first
        for rel in ("policy.py", "state_detector.py", "controller.py"):
            p = repo_path / rel
            if p.exists():
                try:
                    compile(p.read_text(encoding="utf-8"), rel, "exec")
                except SyntaxError as exc:
                    return f"SyntaxError in {rel}: {exc}"
        # Platform static source audit
        try:
            violations = audit_policy_sources(repo_path)
        except Exception as exc:
            violations = [str(exc)]
        if violations:
            return "Static source audit failed (remove os/pathlib/open/etc. from policy files):\n" + "\n".join(violations[:8])
        if not (repo_path / "tests").is_dir():
            return "Missing tests/ directory"
        proc = subprocess.run(
            [os.environ.get("HLRUN_SELFTEST_PYTHON", sys.executable), "-B", "-m", "unittest", "discover", "-s", "tests", "-v"],
            cwd=str(repo_path),
            capture_output=True,
            text=True,
            timeout=40,
            env={"PATH": os.environ.get("PATH", "/usr/bin:/bin"), "HOME": str(repo_path), "PYTHONHASHSEED": "0", "PYTHONPATH": str(repo_path)},
        )
        if proc.returncode != 0:
            return (proc.stderr or "") + "\n" + (proc.stdout or "")
        return ""
