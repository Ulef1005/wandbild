# Security policy

## Reporting a vulnerability

Please report security problems privately: open the repository's **Security** tab and choose **Report a vulnerability**. Do not open a public issue.

Include what you found, how to reproduce it, and the version or commit you tested. You will get a first answer within 14 days. Once a fix is released, the report is published as an advisory with credit to you, unless you prefer otherwise.

## Supported versions

Only the latest release is supported. Fixes are not backported.

## Scope and deployment notes

Wandbild is a self-hosted app meant for a home network or a VPN. Reports are welcome for the app's own code: authentication and tokens, the API, file handling, imports and exports.

Before exposing an install:

- Every caller gets its own token (`APP_TOKEN_<CALLER>`), resolved from the environment or a secret store; never commit a resolved token.
- Keep the app behind a VPN or a reverse proxy that terminates HTTPS.
- Fill in any further setting a deployment must get right.
