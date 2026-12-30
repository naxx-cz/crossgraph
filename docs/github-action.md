# GitHub Action

The reusable action lives at the repository root (`action.yml`). Reference it as:

```yaml
- uses: naxx-cz/crossgraph@v0
```

Pin a release tag such as `@v0.3.0` when you need an immutable version. The moving `v0` tag follows the latest 0.x release.

The action computes the pull request diff (`base...head`), scans the workspace (or opens a pre-built graph), runs `crossgraph impact-diff`, and writes one Markdown report to the job summary. On `pull_request` it also creates or updates a single sticky comment.

## Why uv instead of the GHCR image

The action installs CrossGraph with [uv](https://docs.astral.sh/uv/) from PyPI and pins the version packaged with the action ref (`crossgraph==X.Y.Z`). That path is faster on GitHub-hosted runners than pulling `ghcr.io/naxx-cz/crossgraph`: uv downloads a wheel and resolves a small virtualenv, while the container image has to be pulled and started before the CLI runs. If the pinned PyPI version is not published yet, or it does not contain the action modules, the action installs the package from the action checkout.

Set `install-from: action` to skip PyPI and install the checkout directly.

## Inputs

| Input | Default | Purpose |
| --- | --- | --- |
| `repo` | GitHub repository name | CrossGraph repo that owns the diff |
| `workspace` | `${{ github.workspace }}` | Directory that contains the repositories |
| `config` | discovered `crossgraph.yaml` | Workspace config |
| `extra-repos` | empty | Extra `name=path` or `path` entries, one per line |
| `graph` | empty | Pre-built SQLite graph; skips scan |
| `token-budget` | `4000` | Approximate Markdown token budget |
| `max-items` | `25` | Maximum boundary and repository items before an `N more` note |
| `diagram` | `false` | Append a Mermaid flowchart of the affected subgraph. Default off so comments stay compact and within GitHub's 65,536-character limit |
| `fail-on` | empty | Fail the job at `high`, `medium`, or `low` risk |
| `comment-mode` | `update` | `update` keeps one sticky comment; `create` always posts a new one |
| `comment` | `true` | Set `false` to write only the job summary |
| `diff` | empty | Optional unified diff; otherwise `base...head` |
| `github-token` | `${{ github.token }}` | Token used to write the comment |
| `install-from` | `pypi` | `pypi` or `action` |
| `crossgraph-version` | action package version | PyPI pin |

The default workspace is the pull request repository. Cross-repo blast radius needs the other services too: add them with `config`, `extra-repos`, or a pre-built `graph`.

## Sample workflow

See [examples/github-action.yml](../examples/github-action.yml). Check out with `fetch-depth: 0` so `base...head` is available.

```yaml
- uses: actions/checkout@v4
  with:
    fetch-depth: 0
- uses: naxx-cz/crossgraph@v0
  with:
    token-budget: "4000"
    max-items: "25"
    comment-mode: update
```

## Forks, `pull_request`, and `pull_request_target`

Use `on: pull_request` for the default workflow.

- GitHub gives fork pull requests a **read-only** `GITHUB_TOKEN`. The action still scans the checked-out merge ref, writes the job summary, and skips the comment if the API returns 401 or 403.
- Do not switch the workflow to `pull_request_target` just to get a write token, then check out the fork head and run install, build, or test scripts from that tree. That combination runs untrusted code with repository secrets.
- CrossGraph only needs the diff and a static scan. If you must comment on fork pull requests, keep `pull_request_target` on the **base** branch, check out the base commit for the workflow and action, pass the pull request diff as data, and do not execute code from the fork.

`permissions` for the default workflow:

```yaml
permissions:
  contents: read
  pull-requests: write
```

Same-repository pull requests can post the sticky comment. Forks still get the job summary.
