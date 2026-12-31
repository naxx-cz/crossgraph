"""GitHub Action runner: scan, impact-diff, sticky pull request comment."""

from __future__ import annotations

import json
import os
import subprocess
import sys
import urllib.error
import urllib.request
from pathlib import Path
from typing import Any
from urllib.parse import urlparse

import yaml

from crossgraph.config import load_config
from crossgraph.diagram import GITHUB_COMMENT_CHAR_LIMIT, export_impact, mermaid_comment_block
from crossgraph.gitcmd import git_executable
from crossgraph.pr_comment import (
    COMMENT_MARKER,
    enrich_impact,
    exceeds_fail_on,
    render_comment,
)
from crossgraph.query import QueryService
from crossgraph.scanner import scan_workspace
from crossgraph.store import open_store

USER_AGENT = "crossgraph-github-action"


def main(argv: list[str] | None = None) -> int:
    del argv
    try:
        return run_action()
    except Exception as exc:  # noqa: BLE001 - action entrypoint must surface a clean error
        print(f"crossgraph action failed: {exc}", file=sys.stderr)
        return 1


def run_action() -> int:
    workspace = Path(_env("INPUT_WORKSPACE") or os.environ.get("GITHUB_WORKSPACE") or ".").resolve()
    runner_temp = Path(os.environ.get("RUNNER_TEMP") or workspace / ".crossgraph-action")
    runner_temp.mkdir(parents=True, exist_ok=True)
    event = _load_event()
    pull_request = event.get("pull_request") or {}
    github_repository = os.environ.get("GITHUB_REPOSITORY") or ""
    config_path = _optional_path(_env("INPUT_CONFIG"), workspace)
    extra_repos = _parse_extra_repos(_env("INPUT_EXTRA_REPOS"), workspace)
    graph_path = _optional_path(_env("INPUT_GRAPH"), workspace)
    generated_config = runner_temp / "crossgraph.yaml"
    db_path = runner_temp / "graph.db"

    if graph_path is not None:
        db_url = f"sqlite:///{graph_path}"
        config = load_config(config_path=config_path, workspace=workspace)
    else:
        config_path = _prepare_config(
            workspace=workspace,
            config_path=config_path,
            extra_repos=extra_repos,
            generated_config=generated_config,
            github_repository=github_repository,
        )
        config = load_config(config_path=config_path, workspace=workspace)
        db_url = f"sqlite:///{db_path}"
        scan_workspace(config=config, db_url=db_url)

    store = open_store(db_url, readonly=True)
    diagram_mermaid = None
    try:
        queries = QueryService(store)
        repo_name = _resolve_repo_name(
            requested=_env("INPUT_REPO"),
            config_repos=[item.name for item in config.repos],
            indexed=[row["name"] for row in queries.list_repos()],
            github_repository=github_repository,
        )
        diff_text = _resolve_diff(
            workspace=workspace,
            config=config,
            repo_name=repo_name,
            pull_request=pull_request,
        )
        impact = queries.impact_of_diff(
            repo_name,
            diff=diff_text,
            max_depth=int(_env("INPUT_MAX_DEPTH") or "3"),
        )
        if impact.get("error") and "at least one changed file" in str(impact.get("error")):
            impact = {
                "repo": repo_name,
                "summary": f"Change in {repo_name} has no parsed file diffs.",
                "changed_files": [],
                "touched_boundaries": {},
                "impacted_repos": [],
            }
        elif not impact.get("error"):
            impact = enrich_impact(store, impact)
        diagram_mermaid = None
        if _truthy(_env("INPUT_DIAGRAM"), default=False) and not impact.get("error"):
            exported = export_impact(
                store,
                impact,
                fmt="mermaid",
                max_items=_optional_int(_env("INPUT_MAX_ITEMS")),
                token_budget=_optional_int(_env("INPUT_TOKEN_BUDGET")),
                include_evidence=True,
            )
            diagram_mermaid = str(exported.get("mermaid") or "")
    finally:
        store.close()

    comment = render_comment(
        impact,
        token_budget=_optional_int(_env("INPUT_TOKEN_BUDGET")),
        max_items=_optional_int(_env("INPUT_MAX_ITEMS")),
        link_context=_link_context(
            pull_request=pull_request,
            github_repository=github_repository,
            origin_repo=str(impact.get("repo") or ""),
            config=config,
            workspace=workspace,
        ),
    )
    if diagram_mermaid:
        remaining = GITHUB_COMMENT_CHAR_LIMIT - len(comment) - 2
        block = mermaid_comment_block(diagram_mermaid, remaining_chars=max(0, remaining))
        if block:
            comment = comment.rstrip() + "\n\n" + block
        else:
            comment = (
                comment.rstrip()
                + "\n\nDiagram omitted to stay within the GitHub comment size limit.\n"
            )
    comment_path = Path(os.environ.get("CROSSGRAPH_COMMENT_PATH") or "crossgraph-blast-radius.md")
    comment_path.write_text(comment, encoding="utf-8")
    _write_summary(comment)
    _write_output("comment-path", str(comment_path))
    _write_output("highest-risk", highest_risk_output(impact))
    _write_output("impacted-repos", str(len(impact.get("impacted_repos") or [])))

    should_comment = _truthy(_env("INPUT_COMMENT"), default=True)
    if should_comment:
        _publish_comment(
            comment,
            token=_env("INPUT_GITHUB_TOKEN") or os.environ.get("GITHUB_TOKEN") or "",
            mode=(_env("INPUT_COMMENT_MODE") or "update").strip().lower(),
            pull_request=pull_request,
            github_repository=github_repository,
        )

    fail_on = _env("INPUT_FAIL_ON")
    if fail_on and exceeds_fail_on(impact, fail_on):
        print(f"fail-on={fail_on} matched highest risk {highest_risk_output(impact)}", file=sys.stderr)
        return 2
    return 0


def highest_risk_output(impact: dict[str, Any]) -> str:
    from crossgraph.pr_comment import highest_risk

    return highest_risk(impact) or ""


def _prepare_config(
    *,
    workspace: Path,
    config_path: Path | None,
    extra_repos: list[tuple[str, Path]],
    generated_config: Path,
    github_repository: str,
) -> Path:
    if config_path is not None:
        if not extra_repos:
            return config_path
        loaded = load_config(config_path=config_path, workspace=workspace)
        repos = [{"name": item.name, "path": str(item.path)} for item in loaded.repos]
        known = {item["name"] for item in repos}
        for name, path in extra_repos:
            if name not in known:
                repos.append({"name": name, "path": str(path)})
        generated_config.write_text(
            yaml.safe_dump({"name": loaded.name, "repos": repos}, sort_keys=False),
            encoding="utf-8",
        )
        return generated_config

    repos: list[dict[str, str]] = []
    origin_name = github_repository.split("/")[-1] if github_repository else workspace.name
    if (workspace / ".git").exists() or not extra_repos:
        repos.append({"name": origin_name, "path": str(workspace)})
    else:
        discovered = load_config(workspace=workspace)
        repos.extend({"name": item.name, "path": str(item.path)} for item in discovered.repos)
    known = {item["name"] for item in repos}
    for name, path in extra_repos:
        if name not in known:
            repos.append({"name": name, "path": str(path)})
    generated_config.write_text(
        yaml.safe_dump({"name": origin_name or workspace.name, "repos": repos}, sort_keys=False),
        encoding="utf-8",
    )
    return generated_config


def _resolve_repo_name(
    *,
    requested: str,
    config_repos: list[str],
    indexed: list[str],
    github_repository: str,
) -> str:
    if requested:
        return requested
    names = indexed or config_repos
    github_name = github_repository.split("/")[-1] if github_repository else ""
    if github_name and github_name in names:
        return github_name
    if len(names) == 1:
        return names[0]
    if github_name:
        return github_name
    raise ValueError("Could not determine the CrossGraph repository name; set the repo input")


def _resolve_diff(
    *,
    workspace: Path,
    config: Any,
    repo_name: str,
    pull_request: dict[str, Any],
) -> str:
    diff_input = _env("INPUT_DIFF")
    if diff_input:
        candidate = Path(diff_input)
        if not candidate.is_absolute():
            candidate = (workspace / candidate).resolve()
            if not candidate.exists():
                candidate = Path(diff_input).resolve()
        if candidate.is_file():
            return candidate.read_text(encoding="utf-8")
        return diff_input

    repo_path = workspace
    for item in config.repos:
        if item.name == repo_name:
            repo_path = item.path
            break
    base = (
        _env("INPUT_BASE_SHA")
        or ((pull_request.get("base") or {}).get("sha"))
        or os.environ.get("GITHUB_BASE_SHA")
        or ""
    )
    head = (
        _env("INPUT_HEAD_SHA")
        or ((pull_request.get("head") or {}).get("sha"))
        or os.environ.get("GITHUB_SHA")
        or "HEAD"
    )
    if not base:
        raise ValueError("No pull request base SHA found; pass the diff input or base-sha")
    _git(repo_path, ["rev-parse", "--verify", f"{base}^{{commit}}"])
    _git(repo_path, ["rev-parse", "--verify", f"{head}^{{commit}}"])
    return _git(repo_path, ["diff", "--no-color", f"{base}...{head}"])


def _link_context(
    *,
    pull_request: dict[str, Any],
    github_repository: str,
    origin_repo: str,
    config: Any,
    workspace: Path,
) -> dict[str, Any]:
    head_sha = (
        _env("INPUT_HEAD_SHA")
        or ((pull_request.get("head") or {}).get("sha"))
        or os.environ.get("GITHUB_SHA")
        or ""
    )
    prefixes: dict[str, str] = {}
    repo_github: dict[str, str] = {}
    repo_shas: dict[str, str] = {}
    github_workspace = Path(os.environ.get("GITHUB_WORKSPACE") or workspace).resolve()
    origin_path = workspace.resolve()
    for item in config.repos:
        if item.name == origin_repo:
            origin_path = item.path.resolve()
            break
    for item in config.repos:
        repo_path = item.path.resolve()
        in_origin = repo_path == origin_path or origin_path in repo_path.parents or repo_path in origin_path.parents
        in_checkout = False
        try:
            relative = repo_path.relative_to(github_workspace)
            in_checkout = True
        except ValueError:
            relative = None
        if item.name != origin_repo and not (in_origin and in_checkout):
            continue
        if in_checkout and relative is not None and str(relative) != ".":
            prefixes[item.name] = str(relative).replace("\\", "/")
        if github_repository and in_checkout:
            repo_github[item.name] = github_repository
            if head_sha:
                repo_shas[item.name] = head_sha
    return {
        "server_url": os.environ.get("GITHUB_SERVER_URL") or "https://github.com",
        "github_repository": github_repository,
        "origin_repo": origin_repo,
        "head_sha": head_sha,
        "path_prefixes": prefixes,
        "repo_github": repo_github,
        "repo_shas": repo_shas,
    }


def _publish_comment(
    comment: str,
    *,
    token: str,
    mode: str,
    pull_request: dict[str, Any],
    github_repository: str,
) -> None:
    number = pull_request.get("number") or os.environ.get("GITHUB_PR_NUMBER")
    if not number or not github_repository:
        print("No pull request context; skipped posting a comment.")
        return
    if mode not in {"update", "create"}:
        raise ValueError("comment-mode must be update or create")
    if not token:
        print("No GitHub token available; skipped posting a comment.")
        return
    api = os.environ.get("GITHUB_API_URL") or "https://api.github.com"
    try:
        if mode == "update":
            existing = _find_sticky_comment(api, github_repository, int(number), token)
            if existing is not None:
                _github_request(
                    "PATCH",
                    f"{api}/repos/{github_repository}/issues/comments/{existing}",
                    token,
                    {"body": comment},
                )
                print(f"Updated sticky comment {existing}")
                return
        _github_request(
            "POST",
            f"{api}/repos/{github_repository}/issues/{number}/comments",
            token,
            {"body": comment},
        )
        print("Created blast-radius comment")
    except urllib.error.HTTPError as exc:
        if exc.code in {401, 403}:
            print(
                "GitHub refused to write the pull request comment "
                f"({exc.code}). This is expected for fork pull requests that use "
                "the read-only pull_request token. The job summary still contains the report.",
                file=sys.stderr,
            )
            return
        raise


def _find_sticky_comment(api: str, repository: str, number: int, token: str) -> int | None:
    page = 1
    while page <= 10:
        payload = _github_request(
            "GET",
            f"{api}/repos/{repository}/issues/{number}/comments?per_page=100&page={page}",
            token,
        )
        if not isinstance(payload, list) or not payload:
            return None
        for item in payload:
            body = str(item.get("body") or "")
            if COMMENT_MARKER in body:
                return int(item["id"])
        if len(payload) < 100:
            return None
        page += 1
    return None


def _github_request(method: str, url: str, token: str, body: dict[str, Any] | None = None) -> Any:
    parsed = urlparse(url)
    if parsed.scheme != "https" or not parsed.netloc:
        raise RuntimeError(f"Refusing non-HTTPS GitHub API URL: {url}")
    data = None if body is None else json.dumps(body).encode("utf-8")
    request = urllib.request.Request(  # noqa: S310 - URL scheme is checked above
        url,
        data=data,
        method=method,
        headers={
            "Accept": "application/vnd.github+json",
            "Authorization": f"Bearer {token}",
            "User-Agent": USER_AGENT,
            "X-GitHub-Api-Version": "2022-11-28",
            **({"Content-Type": "application/json"} if body is not None else {}),
        },
    )
    with urllib.request.urlopen(request, timeout=30) as response:  # noqa: S310 - HTTPS Request only
        raw = response.read().decode("utf-8")
    if not raw:
        return None
    return json.loads(raw)


def _write_summary(comment: str) -> None:
    summary_path = os.environ.get("GITHUB_STEP_SUMMARY")
    if not summary_path:
        return
    with Path(summary_path).open("a", encoding="utf-8") as handle:
        handle.write(comment)
        if not comment.endswith("\n"):
            handle.write("\n")


def _write_output(name: str, value: str) -> None:
    output_path = os.environ.get("GITHUB_OUTPUT")
    if not output_path:
        return
    with Path(output_path).open("a", encoding="utf-8") as handle:
        handle.write(f"{name}={value}\n")


def _load_event() -> dict[str, Any]:
    path = os.environ.get("GITHUB_EVENT_PATH")
    if not path:
        return {}
    event_path = Path(path)
    if not event_path.is_file():
        return {}
    return json.loads(event_path.read_text(encoding="utf-8"))


def _parse_extra_repos(raw: str, workspace: Path) -> list[tuple[str, Path]]:
    repos: list[tuple[str, Path]] = []
    for line in raw.replace(",", "\n").splitlines():
        item = line.strip()
        if not item or item.startswith("#"):
            continue
        if "=" in item:
            name, path_text = item.split("=", 1)
        else:
            path_text = item
            name = Path(path_text).name
        path = Path(path_text.strip())
        if not path.is_absolute():
            path = (workspace / path).resolve()
        repos.append((name.strip(), path))
    return repos


def _optional_path(value: str, workspace: Path) -> Path | None:
    if not value:
        return None
    path = Path(value)
    if not path.is_absolute():
        path = workspace / path
    return path.resolve()


def _optional_int(value: str) -> int | None:
    if not value:
        return None
    return int(value)


def _truthy(value: str, *, default: bool) -> bool:
    if not value:
        return default
    return value.strip().lower() not in {"0", "false", "no", "off"}


def _env(name: str) -> str:
    return (os.environ.get(name) or "").strip()


def _git(repo: Path, args: list[str]) -> str:
    result = subprocess.run(
        [git_executable(), "-C", str(repo), *args],
        check=False,
        capture_output=True,
        text=True,
    )
    if result.returncode != 0:
        detail = (result.stderr or result.stdout or "git command failed").strip()
        raise RuntimeError(detail)
    return result.stdout


if __name__ == "__main__":
    raise SystemExit(main())
