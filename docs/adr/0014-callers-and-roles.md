# 0014. Callers and roles: a token per caller, kept as a hash

- **Status:** superseded by [0019](0019-the-rebuild.md)
- **Date:** 2026-12-12
- **Decided by:** the maintainer, in the slicing of [#3](https://github.com/Ulef1005/wandbild/issues/3) (accepted by product 2026-12-11; the maintainer started milestone 1 on 2026-12-12)

## Context

[ADR 0011](0011-api-first.md) asks for one token per caller, revocable without editing the server's environment, and for a log of who made each write. Until now a token was an `APP_TOKEN_<name>` value in the environment, so nothing recorded a caller, and revoking meant a restart. Display screens need a token that reaches one display and nothing else.

## Options considered

1. **Tokens in the environment only.** No migration. No revoke without a restart, no roles, no list of callers.
2. **A `callers` table with a hash per token and a role.** One migration. Revoke is a row update; roles and per-display tokens are columns.

## Decision

Option 2. A caller has a name (unique among live callers), a role (`admin`, `family`, `display`) and the SHA-256 of its token; the token is shown once and never stored. A `display` caller is tied to exactly one display and to no person, and gets 403 on every route except its own screen. An `APP_TOKEN_<name>` value becomes an admin caller on first use, unless a caller of that name exists, so a revoked one stays revoked.

## Consequences

- A revoked token gets 401 on its next call, without a restart.
- Write routes name the allowed roles (`require_role`); a family caller reads Setup but cannot change it.
- A leaked database copy shows hashes, not tokens. The generated tokens are random (256 bits), so a plain SHA-256 is enough; a password-style hash would only slow every call. An `APP_TOKEN_<name>` value is as strong as the operator made it: use a long random one.
- A display screen accepts its own token as a bearer or as `?token=`, because a TV browser cannot set a header. The query form never appears in the log (#3 slice 5), and only that display's token works there.
- Names are compared without regard to case.
- A rotated `APP_TOKEN_<name>` value no longer works once a caller of that name exists: revoke the caller and add a new one.

## Links

[ADR 0011](0011-api-first.md), [docs/data-model.md](../data-model.md), [docs/contract.md](../contract.md).
