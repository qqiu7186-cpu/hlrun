"""Git-backed Heuristic System repository, diff review and rollback."""

from __future__ import annotations

import fnmatch
import io
import shutil
import subprocess
import tarfile
from pathlib import Path

ALLOWED_EXACT = {"policy.py", "state_detector.py", "controller.py", "config.yaml", "memory.md"}
ALLOWED_PATTERNS = ("tests/**/*.py", "tests/*.py", "*.py")
FORBIDDEN_PATTERNS = (
    "environment/**", "env/**", "scoring.py", "scorer.py", "reward.py",
    ".git/**", ".*", "pyproject.toml", "setup.py",
)
MAX_FILE_BYTES = 128 * 1024


def is_path_allowed(rel: str) -> bool:
    rel = rel.replace("\\", "/").lstrip("/")
    if not rel or ".." in rel.split("/") or rel.startswith(".git"):
        return False
    parts = rel.split("/")
    if any(part.startswith(".") for part in parts):
        return False
    for pattern in FORBIDDEN_PATTERNS:
        if fnmatch.fnmatch(rel, pattern):
            return False
    if rel in ALLOWED_EXACT:
        return True
    # Root-level Python modules (new detectors/controllers) and tests are allowed.
    if "/" not in rel and rel.endswith(".py"):
        return True
    if rel.startswith("tests/") and rel.endswith(".py") and "__pycache__" not in parts:
        return True
    return False


class PolicyRepoError(RuntimeError):
    pass


class PolicyRepo:
    def __init__(self, path: str | Path):
        self.path = Path(path).resolve()

    def _git(self, *args: str, check: bool = True) -> str:
        proc = subprocess.run(
            ["git", *args],
            cwd=str(self.path),
            capture_output=True,
            text=True,
            encoding="utf-8",
        )
        if check and proc.returncode != 0:
            raise PolicyRepoError(f"git {' '.join(args)} failed: {proc.stderr.strip()}")
        return proc.stdout.strip()

    @classmethod
    def init_from_template(cls, dest: str | Path, template_dir: str | Path) -> "PolicyRepo":
        dest = Path(dest).resolve()
        dest.mkdir(parents=True, exist_ok=True)
        for item in Path(template_dir).iterdir():
            if item.name == ".git":
                continue
            target = dest / item.name
            if item.is_dir():
                shutil.copytree(item, target, dirs_exist_ok=True, ignore=shutil.ignore_patterns("__pycache__"))
            else:
                shutil.copy2(item, target)
        repo = cls(dest)
        repo._git("init", "-q", "-b", "main")
        repo._git("config", "user.name", "HL Run Controller")
        repo._git("config", "user.email", "controller@hlrun.local")
        (dest / ".gitignore").write_text("__pycache__/\n*.pyc\n", encoding="utf-8")
        # Force-add .gitignore so internal bookkeeping ignores bytecode.
        # Ensure bytecode caches are never committed into policy repositories.
        for cache in dest.rglob("__pycache__"):
            shutil.rmtree(cache, ignore_errors=True)
        repo._git("add", "-A", ".")
        repo._git("commit", "-q", "-m", "v1: initial heuristic system")
        return repo

    def head(self) -> str:
        return self._git("rev-parse", "HEAD")

    def short_head(self) -> str:
        return self._git("rev-parse", "--short=8", "HEAD")

    def resolve_commit(self, ref: str) -> str:
        if ref in ("HEAD", "head"):
            return self.head()
        try:
            return self._git("rev-parse", "--verify", f"{ref}^{{commit}}")
        except PolicyRepoError as exc:
            raise PolicyRepoError(f"Cannot resolve git ref {ref!r}") from exc

    def next_version_tag(self) -> str:
        tags = self._git("tag", "--list", "v*", check=False).splitlines()
        nums = [int(t[1:]) for t in tags if t.startswith("v") and t[1:].isdigit()]
        return f"v{max(nums, default=0) + 1}"

    def tag(self, tag_name: str, commit: str | None = None) -> None:
        self._git("tag", "-f", tag_name, commit or self.head())

    def commit_all(self, message: str, version_tag: str | None = None) -> tuple[str, str | None]:
        self._git("add", "-A")
        self._git("commit", "-q", "-m", message)
        commit = self.head()
        if version_tag:
            self.tag(version_tag, commit)
        return commit, version_tag

    def reset_clean(self, ref: str) -> None:
        self._git("reset", "--hard", ref)
        self._git("clean", "-fd")

    def changed_files(self) -> list[str]:
        raw = subprocess.run(
            ["git", "status", "--porcelain=v1", "-z", "--untracked-files=all"],
            cwd=str(self.path),
            capture_output=True,
            check=True,
        ).stdout.decode("utf-8")
        tokens = raw.split("\0")
        files: list[str] = []
        i = 0
        while i < len(tokens):
            token = tokens[i]
            i += 1
            if not token:
                continue
            status, rel = token[:2], token[3:]
            if status[0] in ("R", "C"):
                if i < len(tokens):
                    files.append(tokens[i])
                    i += 1
            files.append(rel)
        return sorted(set(f for f in files if f))

    def preflight_changes(self, declared_files: list[str] | None = None, max_changed: int = 10) -> tuple[bool, str, list[str]]:
        changed = self.changed_files()
        if not changed:
            return False, "agent produced no file changes", []
        if len(changed) > max_changed:
            return False, f"too many changed files ({len(changed)} > {max_changed})", changed
        disallowed = [f for f in changed if not is_path_allowed(f)]
        if disallowed:
            return False, f"forbidden files modified: {disallowed} (scoring, environment and dotfiles are read-only)", changed
        for rel in changed:
            p = self.path / rel
            if p.is_symlink():
                return False, f"symlinks are not allowed: {rel}", changed
            if p.exists() and p.stat().st_size > MAX_FILE_BYTES:
                return False, f"file exceeds {MAX_FILE_BYTES} bytes: {rel}", changed
        if declared_files:
            declared = sorted({f.replace("\\", "/").lstrip("./") for f in declared_files})
            if declared != sorted(changed):
                return False, f"declared changed_files {declared} do not match actual git changes {changed}", changed
        # Confirm python files compile before spending sandbox budget.
        for rel in changed:
            if rel.endswith(".py"):
                try:
                    compile((self.path / rel).read_text(encoding="utf-8"), rel, "exec")
                except SyntaxError as exc:
                    return False, f"syntax error in {rel}: {exc}", changed
        return True, "ok", changed

    def diff(self, ref_a: str, ref_b: str | None = None) -> str:
        args = ["diff", "--no-color", ref_a]
        if ref_b:
            args.append(ref_b)
        return self._git(*args)

    def diff_stat(self, ref_a: str, ref_b: str | None = None) -> str:
        args = ["diff", "--stat", ref_a]
        if ref_b:
            args.append(ref_b)
        return self._git(*args)

    def export_snapshot(self, dest: str | Path, ref: str | None = None) -> Path:
        """Export an exact file tree without .git or bytecode caches."""
        dest = Path(dest).resolve()
        if dest.exists():
            shutil.rmtree(dest)
        dest.mkdir(parents=True, exist_ok=True)
        if ref is not None:
            commit = self.resolve_commit(ref)
            tar_bytes = subprocess.run(
                ["git", "archive", "--format=tar", commit],
                cwd=str(self.path),
                capture_output=True,
                check=True,
            ).stdout
            with tarfile.open(fileobj=io.BytesIO(tar_bytes)) as tf:
                try:
                    tf.extractall(dest, filter="data")
                except TypeError:  # Python 3.11 early patch releases
                    tf.extractall(dest)
        else:
            for item in self.path.iterdir():
                if item.name in (".git", "__pycache__"):
                    continue
                target = dest / item.name
                if item.is_dir():
                    shutil.copytree(item, target, ignore=shutil.ignore_patterns("__pycache__", "*.pyc"))
                else:
                    shutil.copy2(item, target)
        return dest

    def checkout_ref(self, ref: str) -> None:
        """Checkout `ref` on a detached HEAD so branch pointers like champion never move accidentally."""
        commit = self.resolve_commit(ref)
        self._git("checkout", "--detach", "-f", commit)
        self._git("reset", "--hard", commit)
        self._git("clean", "-fd")
