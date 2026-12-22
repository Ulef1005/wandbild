# 0016. Plan, day types and templates

- **Status:** superseded by [0019](0019-the-rebuild.md)
- **Date:** 2026-12-13
- **Decided by:** the maintainer, who started milestone 2 on 2026-12-13, on the slicing of [#11](https://github.com/Ulef1005/wandbild/issues/11), [#12](https://github.com/Ulef1005/wandbild/issues/12) and [#14](https://github.com/Ulef1005/wandbild/issues/14) (accepted by product 2026-12-13)

## Context

Milestone 1 left the plan inside the playlist: the weekdays that count as school days, the calendars and the child names all sit in the plan, the TV's day type has four words (`School day`, `Bank holiday`, `Holiday`, `Free day`), and a screen is a fixed layout. Milestone 2 makes the plan something an Admin edits per display, with day types that follow the real week and screens that come from templates.

## Options considered

1. **Keep the rules in each plan.** A second display repeats the calendars and rules, and a calendar link would land in a plan.
2. **House-wide rules and calendars, plans per display.** One rule list and up to four calendars for the house; each display has its own plan that reads the house's day type.
3. **Rules per display.** Flexible, and three places to fix a school holiday.

## Decision

Option 2.

- **Day types are house-wide.** The rule list and the calendars are kept once, in one store row, not in a plan. A calendar link never enters a plan, the store listing or a log; only the names of the `WANDBILD_CAL_*` secrets do.
- **Children come from People** (kind child). With no child in People every day is a Free day.
- **The house's words follow the colour screens:** `School day`, `Public holiday`, `School holidays`, `Day off`, `Free day`. They replace `Bank holiday` and `Holiday`. A child's own type keeps its internal id (`school`, `weekend`, `public-holiday`, `school-holidays`, `day-off`).
- **The TV's day type** is `School day` when one child has school; else the first of `Public holiday`, `School holidays`, `Day off` that any child has; else `Free day`.
- **Plans belong to displays.** A plan is edited per display and keyed by the five words; a display can have its own copy of a shared plan.
- **A screen is a template.** A template names an art share and columns of blocks; the engine renders it into the picture. The old layout model is retired last, behind its own gate.

## Consequences

- The words `Bank holiday` and `Holiday` disappear from the API. No stored plan uses them: the plan's cells are still `School day` and `Free day` until the slot plan (#12) reads the five words.
- `GET /api/v1/daytypes` answers the new words; the contract says so.
- The later slices of #11, #12 and #14 build on this record and do not decide these points again.

## Links

[ADR 0011](0011-api-first.md), [docs/contract.md](../contract.md), [docs/data-model.md](../data-model.md).
