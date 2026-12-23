# ADR 0044: API Token Scopes

## Status

Accepted.

## Context

Workspace API tokens were always read-only. Automation also needs to create
paper orders, reports and other changes without a browser session.

## Decision

1. Replace the `read_only` flag on `ApiToken` with a `scopes` list. Valid
   values are `read` and `write`.
2. New tokens default to `["read"]`. The API and `/operations` page can request
   `["read", "write"]`.
3. The scope middleware requires `read` for safe methods and `write` for
   unsafe methods. Tokens still only reach their own workspace.
4. Store and return scopes in the API and audit metadata.

## Consequences

- Read-only tokens keep the old behavior by default.
- Write tokens can change data in their workspace, so treat them like
  passwords and revoke them when no longer needed.
