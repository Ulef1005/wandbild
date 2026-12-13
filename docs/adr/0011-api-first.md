# 0011. API-first: every function is one versioned API route

- **Status:** accepted
- **Date:** 2026-12-10
- **Decided by:** the maintainer

## Context

The admin app needs a server route for each of its functions: the plan, calendars, templates, art review, settings. The same functions should be reachable by others: Home Assistant, agents, scripts, and users of the open-source release. The maintainer's requirement was everything in the API, as far as the effort allows.

At the time of the decision the server has only read routes (`/health`, `/tv`, `/preview`, `/daytypes` and the preview helpers), all behind one bearer check. `require_token` accepts any `APP_TOKEN_<name>` value from the environment, so callers already hold their own tokens, but nothing records which caller made a call, a token is revoked only by editing the environment, and no route carries a version. The first write route, `PUT /plan`, waits on this decision.

## Options considered

1. **Internal routes plus a public subset.** The admin app gets its own routes; a smaller, stable API is added beside them for outside callers. The functions others want are built and maintained twice, and the two drift.
2. **API-first.** Every function is one versioned API route. The admin app is one client among the others and has no routes of its own.

Recommendation at the time: API-first. The admin app needs a route for each function either way. With four kinds of outside caller, one set of routes costs less than two.

## Decision

Option 2. Every Wandbild function is one versioned API route. The admin app is one client, like Home Assistant, agents, scripts and other users. There is no internal route set beside the API.

## Consequences

- **One token per caller,** each revocable in the admin app's Settings, without editing the server's environment.
- **A version in the path.** An OpenAPI file is kept in the repo, checked against the routes the server serves, and published with the user docs.
- **Write calls are logged with the caller's name,** never its token.
- **Reached on the home network only,** unless the maintainer decides otherwise. On 2026-12-13 the maintainer decided that a Tailscale network counts as home: the shared CGNAT block 100.64.0.0/10, which Tailscale uses for its IPv4 addresses, is allowed next to the private, loopback and link-local ranges. The block is shared space, not private: any other network that uses it (an ISP's carrier-grade NAT, another overlay) is let in too. The home-network rule is a convenience; the token is the control.
- **`PUT /plan` is the first route under this rule.** It is built with the version prefix, the per-caller token and the caller log from the start.
- **Rules out** admin-only routes and helpers outside the versioned API. The existing read routes move under the prefix as the work reaches them.
- **Still open:**
  - the auth scheme for the admin app itself (a stored token, or a sign-in that issues one);
  - the exact version prefix.

## Note, 2026-12-12

The version prefix is `/api/v1`. Callers, roles and the stored token hashes are decided in [ADR 0014](0014-callers-and-roles.md). The admin app's own sign-in is #5.

## Links

[docs/contract.md](../contract.md), [ADR 0007](0007-data-model-and-engine.md).
