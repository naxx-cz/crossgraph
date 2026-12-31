"""Change detection for incremental repository scans."""

from __future__ import annotations

import hashlib
import subprocess
from dataclasses import dataclass, field
from pathlib import Path

from crossgraph.config import RepoConfig
from crossgraph.extract.pipeline import list_indexable_files
from crossgraph.gitcmd import git_executable


@dataclass
class FileChangeSet:
    added: list[str] = field(default_factory=list)
    modified: list[str] = field(default_factory=list)
    deleted: list[str] = field(default_factory=list)
    unchanged: list[str] = field(default_factory=list)
    hashes: dict[str, tuple[str, float | None]] = field(default_factory=dict)
    head_sha: str | None = None
    used_git: bool = False


def hash_file(path: Path) -> tuple[str, float | None]:
    digest = hashlib.sha256()
    mtime: float | None = None
    try:
        stat = path.stat()
        mtime = stat.st_mtime
        digest.update(path.read_bytes())
    except OSError:
        return "", mtime
    return digest.hexdigest(), mtime


def detect_repo_changes(
    repo: RepoConfig,
    *,
    ignore: list[str] | None = None,
    previous_hashes: dict[str, dict] | None = None,
    last_commit_sha: str | None = None,
    full: bool = False,
) -> FileChangeSet:
    current_files = {relative: path for path, relative in list_indexable_files(repo, ignore)}
    hashes = {relative: hash_file(path) for relative, path in current_files.items()}
    previous_hashes = previous_hashes or {}
    head_sha = git_head_sha(repo.path)
    result = FileChangeSet(hashes=hashes, head_sha=head_sha)

    if full or not previous_hashes:
        result.added = sorted(current_files)
        result.deleted = sorted(path for path in previous_hashes if path not in current_files)
        return result

    git_paths = None
    if head_sha and last_commit_sha:
        git_paths = git_changed_paths(repo.path, last_commit_sha)
        if git_paths is not None:
            result.used_git = True

    if git_paths is None:
        return _hash_diff(result, current_files, previous_hashes)

    disk_deleted = {path for path in previous_hashes if path not in current_files}
    candidates_added = {path for path in current_files if path not in previous_hashes}
    candidates_modified = set()
    for path in git_paths:
        if path in current_files and path in previous_hashes:
            candidates_modified.add(path)
        elif path in current_files:
            candidates_added.add(path)
        else:
            disk_deleted.add(path)

    for path in current_files:
        previous = previous_hashes.get(path)
        current_hash = hashes[path][0]
        if previous is None:
            candidates_added.add(path)
            candidates_modified.discard(path)
            continue
        if previous.get("content_sha256") != current_hash:
            if path not in candidates_added:
                candidates_modified.add(path)
        elif path in candidates_modified:
            candidates_modified.discard(path)

    unchanged = [
        path
        for path in current_files
        if path not in candidates_added and path not in candidates_modified
    ]
    result.added = sorted(candidates_added)
    result.modified = sorted(candidates_modified)
    result.deleted = sorted(disk_deleted)
    result.unchanged = sorted(unchanged)
    return result


def _hash_diff(
    result: FileChangeSet,
    current_files: dict[str, Path],
    previous_hashes: dict[str, dict],
) -> FileChangeSet:
    added: list[str] = []
    modified: list[str] = []
    unchanged: list[str] = []
    for path in current_files:
        previous = previous_hashes.get(path)
        current_hash = result.hashes[path][0]
        if previous is None:
            added.append(path)
        elif previous.get("content_sha256") != current_hash:
            modified.append(path)
        else:
            unchanged.append(path)
    deleted = [path for path in previous_hashes if path not in current_files]
    result.added = sorted(added)
    result.modified = sorted(modified)
    result.deleted = sorted(deleted)
    result.unchanged = sorted(unchanged)
    return result


def git_head_sha(repo_path: Path) -> str | None:
    if not _is_git_repo(repo_path):
        return None
    output = _git(repo_path, "rev-parse", "HEAD")
    return output.strip() if output else None


def git_changed_paths(repo_path: Path, last_commit_sha: str) -> set[str] | None:
    if not _is_git_repo(repo_path):
        return None
    if not _commit_exists(repo_path, last_commit_sha):
        return None
    diff = _git(repo_path, "diff", "--name-status", "--relative", f"{last_commit_sha}..HEAD")
    status = _git(repo_path, "status", "--porcelain", "--relative")
    if diff is None or status is None:
        return None
    paths: set[str] = set()
    paths.update(_parse_name_status(diff))
    paths.update(_parse_porcelain(status))
    return paths


def _is_git_repo(repo_path: Path) -> bool:
    # Require a repository root so nested folders inside a parent work tree
    # fall back to content hashes instead of inheriting the parent git history.
    return (repo_path / ".git").exists()


def _commit_exists(repo_path: Path, sha: str) -> bool:
    output = _git(repo_path, "rev-parse", "--verify", f"{sha}^{{commit}}")
    return bool(output)


def _git(repo_path: Path, *args: str) -> str | None:
    try:
        completed = subprocess.run(
            [git_executable(), "-C", str(repo_path), *args],
            check=False,
            capture_output=True,
            text=True,
        )
    except OSError:
        return None
    if completed.returncode != 0:
        return None
    return completed.stdout


def _parse_name_status(output: str) -> set[str]:
    paths: set[str] = set()
    for raw in output.splitlines():
        line = raw.strip()
        if not line:
            continue
        parts = line.split("\t")
        status = parts[0]
        if status.startswith("R") or status.startswith("C"):
            if len(parts) >= 3:
                paths.add(_unquote(parts[1]))
                paths.add(_unquote(parts[2]))
            continue
        if len(parts) >= 2:
            paths.add(_unquote(parts[1]))
    return paths


def _parse_porcelain(output: str) -> set[str]:
    paths: set[str] = set()
    for raw in output.splitlines():
        if len(raw) < 4:
            continue
        entry = raw[3:]
        if " -> " in entry:
            old, new = entry.split(" -> ", 1)
            paths.add(_unquote(old))
            paths.add(_unquote(new))
        else:
            paths.add(_unquote(entry))
    return paths


def _unquote(path: str) -> str:
    value = path.strip()
    if len(value) >= 2 and value[0] == '"' and value[-1] == '"':
        value = value[1:-1].encode("utf-8").decode("unicode_escape")
    return value.replace("\\", "/")
