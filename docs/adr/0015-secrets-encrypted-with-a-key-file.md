# 0015. Secrets: encrypted in the database with a key file

- **Status:** accepted
- **Date:** 2026-12-10
- **Decided by:** the maintainer, in the slicing of [#7](https://github.com/Ulef1005/wandbild/issues/7) (decision D2, "Encrypted, key file"; accepted by product 2026-12-10)

## Context

The admin app saves connection secrets (the Home Assistant token, an AI provider key, the Telegram bot token, calendar links and passwords) so that a family member does not edit the server's environment. They need a safe place at rest, and nothing may read one back over the API ([ADR 0011](0011-api-first.md)).

## Options considered

1. **Environment only.** Nothing new to protect. No change from the app, and a restart for every edit.
2. **Plain text in the database.** Simple. A copy of the database file shows every secret.
3. **Encrypted in the database, key in a file beside it.** A copy of the database alone shows nothing. Needs the `cryptography` package.

## Decision

Option 3. `wandbild/config_store.py` reads a name from the `settings` table, then the `secrets` table, then the environment, so a host that has only an environment keeps working. A secret is encrypted with Fernet (AES-128-CBC with an HMAC) under a key in `secrets.key` in the state folder, created with mode 0600 on the first write and never overwritten. No route returns a value; a route says only that a name is set, missing, or set by pairing.

## Consequences

- A database file that leaves the machine alone does not show a secret.
- A backup that holds the state folder holds the key file too, so it does not protect against a stolen backup. Keep the key file out of any copy that must not be able to read the secrets.
- Losing the key file makes the stored secrets unreadable: they read as missing, and the admin sets them again.
- `cryptography` (Apache-2.0 or BSD-3-Clause), with `cffi` and `pycparser`, is a new runtime dependency. Hosts must install it from `requirements.txt` before this version runs.

## Links

[ADR 0011](0011-api-first.md), [docs/data-model.md](../data-model.md), [docs/contract.md](../contract.md).
