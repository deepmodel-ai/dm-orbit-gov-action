# dm-orbit-gov-action

Reusable **composite** GitHub Action (Python) for **Orbit AI Governance** evidence collection.

**Repository:** https://github.com/deepmodel-ai/dm-orbit-gov-action

## What it does

1. Calls hosted **dm-orbit-mcp** `health` (auth + connectivity).
2. Collects **changed files** for the PR/push (capped; never uploads the full repo).
3. Calls MCP `validate_changed_files` with that payload.
4. **Orbit API** (via MCP) looks for secrets in the files, loads applicable controls, runs LLM evaluation, and writes scanner evidence.
5. Fails the job when any **Required** control has `passed=false` (default).

## Install in an agent repo

### 1. Create repository secrets

Settings → Secrets and variables → Actions → **Secrets** (not Variables):

| Secret | Value |
|--------|--------|
| `ORBIT_SCANNER_TOKEN` | Opaque `orb_sc_…` from Orbit Admin → scanner credentials |
| `ORBIT_AGENT_SPEC_IDENTIFIER` | Capability UUID (`agent_spec_identifier`) |

`secrets.*` and `vars.*` are different. Store values under Secrets and pass `${{ secrets.NAME }}`.

### 2. Workflow

In the **agent repo**, create `.github/workflows/orbit-governance.yml` and paste:

```yaml
name: Orbit governance evidence

on:
  push:
    branches: [main]
  pull_request:
    branches: [main]
  workflow_dispatch:

jobs:
  evidence:
    runs-on: ubuntu-latest
    steps:
      - uses: actions/checkout@v4
        with:
          fetch-depth: 0
      - name: Orbit governance scan
        uses: deepmodel-ai/dm-orbit-gov-action@temp/orbit-stg
        with:
          orbit_scanner_token: ${{ secrets.ORBIT_SCANNER_TOKEN }}
          agent_spec_identifier: ${{ secrets.ORBIT_AGENT_SPEC_IDENTIFIER }}
          target_role: CANDIDATE
```

Pin to `@temp/orbit-stg` while testing staging MCP. For production, pin a release tag (e.g. `@v0.4.0`).

The Action does **not** read GitHub secrets by name automatically — pass them via `with:`.

Targeting is **capability + role only** (`agent_spec_identifier` + `target_role`). There is no `agent_spec_id` input on this Action.

## Secrets, re-runs and unchanged code

- **Secrets in the code:** a key found in a changed file fails control `IAM-04`. The log gives the file, line and type, never the value. Remove the key from the code, replace it with a new one and keep that in a secret manager. A `gitleaks:allow` comment has no effect.
- **Re-runs:** Orbit records every attempt of a GitHub run (`gha-<run id>-<attempt>`), and the newest one is the current result.
- **Unchanged code:** when the files and controls are the same as in an earlier check, Orbit uses that result again and says so in the log. A re-run without a change therefore gives the same result.

## Inputs

| Input | Required | Default | Description |
|-------|----------|---------|-------------|
| `orbit_scanner_token` | yes | — | Opaque `orb_sc_…` |
| `agent_spec_identifier` | yes | — | Capability UUID |
| `target_role` | no | `CANDIDATE` | `CANDIDATE` (pre–go-live) or `PRODUCTION` (live / continuous). Wrong role after go-live returns `GOV_TARGET_ROLE_UNAVAILABLE` with `available_roles`. |
| `repository` | no | from `GITHUB_REPOSITORY` | Canonical `github:owner/repo` if credential is repo-scoped |
| `fail_on_required` | no | `true` | Fail job if Required controls fail |
| `source` | no | `ci` | `ci` or `local` |

**Not customer inputs:** Orbit API base URL, MCP URL, AI gateway secrets.

## Outputs

| Output | Description |
|--------|-------------|
| `controls_evaluated` | Number of controls evaluated |
| `required_failed` | Number of Required controls that failed |
| `tier` | Tier key returned by Orbit |
| `results` | JSON array of per-control results |
| `raw_llm_output` | Raw LLM JSON from Orbit |

## Local smoke test

```bash
python -m pip install -e ".[dev]"
cp .env.example .env   # fill ORBIT_SCANNER_TOKEN + INPUT_AGENT_SPEC_IDENTIFIER
python scripts/run_local_action_test.py
```

## Failure behavior

| Case | Result |
|------|--------|
| Missing / invalid `orb_sc_` | Job fails (`GOV_SCANNER_CREDENTIAL_*` via MCP) |
| Empty identifier (`vars` used for a Secret) | Job fails at input validation |
| Wrong `target_role` after go-live (e.g. still `CANDIDATE`) | Job fails with `GOV_TARGET_ROLE_UNAVAILABLE: … Available roles: PRODUCTION` |
| Capability / requested role is **retired** | Job fails with `AGENT_SPEC_RETIRED: …` |
| Unknown capability / wrong workspace | Job fails with `GOV_SCANNER_TARGET_NOT_FOUND` |
| MCP / Orbit HTTP / timeout | Job fails with `CODE: message` error annotation |
| Required control `passed=false` | Job fails when `fail_on_required=true` |
| Secret found in a changed file | `IAM-04` fails. The job fails when `IAM-04` is Required and `fail_on_required=true` |
| Recommended-only failures | Job succeeds (outputs still list findings) |
