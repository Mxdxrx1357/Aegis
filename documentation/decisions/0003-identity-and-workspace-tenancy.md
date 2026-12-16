# ADR 0003: Identity and Workspace Tenancy

## Status

Accepted (milestone 3).

## Context

Aegis is multi-tenant. User-owned data (strategies, backtests, paper accounts,
portfolios) must be isolated per customer. Shared market data (instruments,
candles) must stay in one copy for all tenants. We need the identity and tenancy
models before any user-owned resource is built.

## Decision

1. **Custom user model `accounts.User`.**
   - Primary key is a UUID. It is safe to expose in URLs.
   - Email is the login identifier (`USERNAME_FIELD`). There is no username.
   - Emails are stored lowercase. A database `UniqueConstraint` on
     `Lower("email")` makes uniqueness case-insensitive.
   - `AUTH_USER_MODEL = "accounts.User"` is set from the first migration. A
     custom user model is hard to add later.
   - Passwords use Django's default hasher and validators.

2. **`workspaces.Workspace`.**
   - UUID primary key, `name`, globally unique `slug` for URLs, and
     `created_by` (`on_delete=PROTECT`).
   - `is_active` allows soft shutdown of a tenant.

3. **`workspaces.Membership`.**
   - Joins a user to a workspace with one role: `owner`, `admin`, `member`,
     `viewer`.
   - `UNIQUE (workspace, user)` means one membership per user per workspace.
   - A database check constraint limits `role` to the four known values.
   - The workspace creator is recorded both on `Workspace.created_by` and as an
     `owner` membership. The service `create_workspace` writes both rows in one
     transaction.

4. **`workspaces.AuditLog`.**
   - Append-only rows with `workspace`, optional `actor`, `action`,
     `target_type`, `target_id`, JSON `metadata` and UTC `created_at`.
   - Rows change only when the workspace is deleted (`CASCADE`).

5. **Services.** Workspace creation and membership changes go through
   `apps.workspaces.services`. Views and other apps do not write these models
   directly.

## Consequences

- Every user-owned model added later gets a `workspace` foreign key and is
  queried through the caller's membership. The workspace id from a request is
  never trusted on its own.
- Ownership transfer is a membership change, not a move of a column. The
  `created_by` field stays as a record of who created the workspace.
- A user who created a workspace cannot be deleted while that workspace exists.
- Login and token endpoints, permission classes and rate limits for
  authentication are built in the next step of milestone 3 on top of these
  models.
