"""Parse unified git diffs and resolve changed files for impact analysis."""

from __future__ import annotations

import re
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from crossgraph.gitcmd import git_executable
from crossgraph.models import NodeKind
from crossgraph.query.common import normalize_path
from crossgraph.store import GraphStore

HUNK_RE = re.compile(r"^@@ -(\d+)(?:,(\d+))? \+(\d+)(?:,(\d+))? @@")
DIFF_GIT_RE = re.compile(r"^diff --git a/(.+) b/(.+)$")


@dataclass(slots=True)
class HunkRange:
    old_start: int
    old_count: int
    new_start: int
    new_count: int

    @property
    def new_end(self) -> int:
        if self.new_count <= 0:
            return self.new_start
        return self.new_start + self.new_count - 1

    def overlaps(self, start: int | None, end: int | None) -> bool:
        if start is None:
            return False
        node_end = end if end is not None else start
        hunk_end = self.new_end
        return not (node_end < self.new_start or start > hunk_end)


@dataclass
class FileDiff:
    path: str
    old_path: str | None = None
    deleted: bool = False
    added: bool = False
    hunks: list[HunkRange] = field(default_factory=list)


def parse_unified_diff(diff: str) -> list[FileDiff]:
    files: list[FileDiff] = []
    current: FileDiff | None = None
    pending_old: str | None = None

    def ensure(path: str) -> FileDiff:
        nonlocal current
        normalized = normalize_path(path)
        if current is not None and current.path == normalized:
            return current
        current = FileDiff(path=normalized, old_path=pending_old)
        files.append(current)
        return current

    for raw_line in diff.splitlines():
        line = raw_line.rstrip("\n")
        git_match = DIFF_GIT_RE.match(line)
        if git_match:
            pending_old = normalize_path(git_match.group(1))
            current = FileDiff(path=normalize_path(git_match.group(2)), old_path=pending_old)
            files.append(current)
            continue
        if line.startswith("rename from "):
            pending_old = normalize_path(line.removeprefix("rename from ").strip())
            if current is not None:
                current.old_path = pending_old
            continue
        if line.startswith("rename to "):
            path = normalize_path(line.removeprefix("rename to ").strip())
            if current is None:
                current = FileDiff(path=path, old_path=pending_old)
                files.append(current)
            else:
                current.path = path
            continue
        if line.startswith("--- "):
            old = line[4:].strip()
            if old != "/dev/null":
                pending_old = normalize_path(old)
                if current is not None and not current.old_path:
                    current.old_path = pending_old
            elif current is not None:
                current.added = True
            continue
        if line.startswith("+++ "):
            new = line[4:].strip()
            if new == "/dev/null":
                if current is None and pending_old:
                    current = FileDiff(path=pending_old, old_path=pending_old, deleted=True)
                    files.append(current)
                elif current is not None:
                    current.deleted = True
                    if pending_old:
                        current.path = pending_old
            else:
                current = ensure(new)
                if pending_old == current.path:
                    pass
                elif pending_old and pending_old != current.path:
                    current.old_path = pending_old
            continue
        hunk = HUNK_RE.match(line)
        if hunk and current is not None:
            old_start = int(hunk.group(1))
            old_count = int(hunk.group(2) or "1")
            new_start = int(hunk.group(3))
            new_count = int(hunk.group(4) or "1")
            current.hunks.append(
                HunkRange(
                    old_start=old_start,
                    old_count=old_count,
                    new_start=new_start,
                    new_count=new_count,
                )
            )
    # Drop empty placeholder files created only from unmatched headers.
    return [item for item in files if item.path]


def changed_files_from_paths(paths: list[str]) -> list[FileDiff]:
    result = []
    seen: set[str] = set()
    for path in paths:
        normalized = normalize_path(path)
        if not normalized or normalized in seen:
            continue
        seen.add(normalized)
        result.append(FileDiff(path=normalized))
    return result


def repo_disk_path(store: GraphStore, repo: str) -> Path | None:
    for node in store.list_nodes(kind=NodeKind.REPOSITORY):
        if node.name == repo and node.path:
            return Path(node.path)
    return None


def git_diff_for_ref(repo_path: Path, git_ref: str) -> str:
    if not repo_path.exists():
        raise FileNotFoundError(f"Repository path does not exist: {repo_path}")
    command = [git_executable(), "-C", str(repo_path), "diff", "--no-color", git_ref]
    try:
        completed = subprocess.run(
            command,
            check=False,
            capture_output=True,
            text=True,
            timeout=30,
        )
    except (OSError, subprocess.TimeoutExpired) as exc:
        raise RuntimeError(f"Failed to run git diff for {git_ref!r}: {exc}") from exc
    if completed.returncode != 0:
        detail = (completed.stderr or completed.stdout or "git diff failed").strip()
        raise RuntimeError(detail)
    return completed.stdout
