# Security scanning

CrossGraph uses free GitHub and open-source scanners. Results for SARIF-producing jobs appear in the repository Security tab after code scanning is enabled.

| Scan | Workflow | What it covers |
| --- | --- | --- |
| CodeQL | [`.github/workflows/codeql.yml`](../.github/workflows/codeql.yml) | Python application code and first-party JavaScript/TypeScript UI assets. Fixture trees and vendored `cytoscape.min.js` are excluded. |
| pip-audit | [`.github/workflows/security.yml`](../.github/workflows/security.yml) | Known vulnerabilities in the locked Python dependencies exported from `uv.lock`. |
| Ruff `S` rules | same | Bandit-equivalent Python security lints on `src` and `tests`. |
| gitleaks | same | Secret patterns in the full git history on every pull request and `main` push. |
| Trivy | same | HIGH and CRITICAL findings in the built Docker image. The job fails only when a fix is available. SARIF is uploaded to code scanning. |
| OpenSSF Scorecard | [`.github/workflows/scorecard.yml`](../.github/workflows/scorecard.yml) | Supply-chain checks on `main`, with published results and a badge. |
| Dependabot | [`.github/dependabot.yml`](../.github/dependabot.yml) | Weekly grouped updates for uv, GitHub Actions, the Docker base image, and Compose images. Pull request titles use Conventional Commit prefixes. |

CI (`.github/workflows/ci.yml`) stays focused on tests, packaging, and image publish.

## Accepted findings and false positives

These items were reviewed when scanning was added. They are accepted or suppressed because they are not exploitable in this project:

- **gitleaks `curl-auth-header` in git history.** Older README snippets used `Authorization: Bearer replace-me` and `<secret>` placeholders. `.gitleaks.toml` allowlists those documented examples. Current docs still use the same placeholders.
- **Ruff `S101` in tests.** pytest assertions are required. `tests/**` ignores `S101`.
- **Ruff `S104` for `0.0.0.0`.** In `extract/infra.py` this string is a hostname alias found in scanned configs, not a server bind. Tests that mention bind addresses ignore `S104`. The HTTP server binds `0.0.0.0` only when the operator asks for it, and non-loopback binds require an API token unless `--allow-unauthenticated` is set.
- **Ruff `S603` / `S607` for git.** CrossGraph shells out to `git` with a resolved executable path and an argument list. `shell=True` is not used. Source files ignore `S603`; tests ignore `S603` and `S607`.
- **Ruff `S112` in SQL dialect fallback.** sqlglot raises different errors per dialect. The parser logs nothing and tries the next dialect. The `continue` is marked `noqa: S112`.
- **Ruff `S324` / SHA-1.** SHA-1 is used only to shorten stable graph and Mermaid identifiers. Calls pass `usedforsecurity=False`.
- **Trivy OS findings without a Debian fix.** The image scan ignores unfixed HIGH/CRITICAL CVEs so the job tracks issues that can be patched. Unfixed base-image findings remain visible in SARIF when Trivy reports them at lower policy, and Dependabot watches the `python:3.12-slim` tag.
- **Scorecard.** Scorecard is informational. A low score does not fail CI. Branch protection, token permissions, and pinned Actions in older workflows can keep some checks below the maximum.

## Local commands

```bash
uv sync --frozen --extra dev
uv pip install pip-audit
uv run pip-audit
uv run ruff check --select S src tests
gitleaks detect --source . --redact --config .gitleaks.toml
docker build -t crossgraph:scan .
trivy image --severity HIGH,CRITICAL --ignore-unfixed crossgraph:scan
```

## Repository settings the owner must enable

These GitHub settings are not fully controlled by workflow files:

1. **Settings → Advanced Security → Private vulnerability reporting**: Enable. Required for the reporting path in [SECURITY.md](../SECURITY.md).
2. **Settings → Advanced Security → Dependabot alerts**: Enable.
3. **Settings → Advanced Security → Dependabot security updates**: Enable. Version updates already run from `dependabot.yml`; security updates need this toggle.
4. **Settings → Advanced Security → Code scanning**: Keep enabled so CodeQL, Trivy, and Scorecard can upload SARIF. For a public repository this is free. If the first CodeQL run cannot upload results, set CodeQL analysis to **Advanced** (this repository ships workflow files) rather than Default, so GitHub does not replace `codeql.yml`.
5. **Settings → Advanced Security → Secret scanning** and **Push protection**: already enabled on this public repository; leave them on. gitleaks is an additional history scan.
6. **Settings → Actions → General → Workflow permissions**: keep the default `GITHUB_TOKEN` read-only. Security workflows declare the extra `security-events: write` and Scorecard `id-token: write` scopes they need.
