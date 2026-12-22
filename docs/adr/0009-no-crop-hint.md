# 0009. No crop hint; the chosen tagging model sets the utility flag and proposes Family friendly

- **Status:** superseded by [0019](0019-the-rebuild.md)
- **Date:** 2026-12-10
- **Decided by:** the maintainer, in the admin app's wireframe review
- **Supersedes:** an earlier plan (the card-writing rules) for an on-device Vision step on a Mac at import, the rule that a Mac's on-device model writes every card, and the rule that only a person rates whether a picture is family friendly

## Context

The earlier plan gave Vision on a Mac two jobs on each new picture card: a crop hint and the utility flag. The crop hint came from a block design where a picture had to fill a fixed box and was cut to fit. The approved school-morning wall hangs a picture whole, in its frame, on a white wall; it is never cut on the art screen. Vision runs only on a Mac, not on the server, so keeping either job means a Mac helper on every import.

The admin app's wireframes move the import into the app, with a choice of tagging provider (Anthropic, OpenRouter, or a Mac's on-device model), and make Family friendly a tag topic (Yes, Check first, No).

## Options considered

1. **Drop the crop hint.** Pictures always hang whole; no Mac helper unless the Mac provider is chosen.
2. **Keep it optional.** The Mac helper adds a crop hint when it is reachable; a small art area may show a detail.
3. **Keep the earlier plan.** Every import waits for the Mac helper.

For the utility flag: the tagging model sets it, Vision keeps it (Mac helper on every import), or it is dropped.

For the family rating: the tagging model proposes it, or only a person sets it in Art review.

## Decision

Option 1: no crop hint, and Vision is not part of the import.

- **Provider:** the card is written by the tagging provider chosen in Settings: Anthropic, OpenRouter or a Mac's on-device model.
- **Utility flag:** that provider also marks screenshots and order templates; marked pictures go to Art review.
- **Family friendly:** that provider proposes Yes, Check first or No. Check first goes to Art review. Pictures tagged Check first or No are never shown.

## Consequences

- The import needs no Mac, unless a Mac's on-device model is the chosen tagging provider.
- The card instruction gets the utility flag, and the family field becomes the Family friendly tag (Yes, Check first, No).
- With the Mac provider, every picture arrives as Check first and goes to Art review: in a test, the on-device model let through a picture a person had rated "no". With Anthropic or OpenRouter a wrong Yes is not held back; a person can refuse the picture in Art review later.
- The Vision step of the earlier plan is not built.
- A tall picture in a small art area (for example 1/3) hangs whole and small. If that looks wrong on the wall, a crop is a new decision.
