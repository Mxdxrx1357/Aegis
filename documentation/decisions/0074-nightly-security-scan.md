# 0074 - Nightly scheduled security scan

## Status

Accepted (Phase 12 follow-up - supply chain).

## Context

The blocking `dependency-audit`, `frontend-audit` and `container-scan` jobs
in CI only run on pushes and pull requests. A new advisory published against
unchanged Python requirements, the unchanged `bun.lock` or an unchanged base
image would not be noticed until the next commit. This is the residual risk
recorded under T-19 in the threat model.

## Decision

Add `.github/workflows/security-scan.yml`, which runs every day at 04:23 UTC
and on manual dispatch:

- **Backend dependency vulnerability scan** runs
  `pip-audit -r ../requirements.txt`.
- **Frontend dependency audit** runs `bun audit --audit-level=high` against
  `package.json` and `bun.lock` (no install is needed).
- **Container image vulnerability scan** builds the backend, runner and
  frontend images and scans them with Trivy (`aquasecurity/trivy-action`
  pinned to the v0.36.0 commit) for fixable HIGH/CRITICAL OS and library
  vulnerabilities.
- **Failure tracking** (`report-failure`) opens or updates an issue labeled
  `security-scan` with the failing checks and the run link when any job fails.

## Consequences

A newly published advisory or base-image vulnerability shows up within a day
without waiting for a commit, and the tracking issue keeps it visible until it
is fixed. The nightly run duplicates the checks CI already runs on every
change, so it does not replace them. The image scan rebuilds all three images
nightly, which costs a few runner minutes.
