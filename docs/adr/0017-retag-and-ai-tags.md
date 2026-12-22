# 0017. Re-tagging the vault and the record of the AI's tags

- **Status:** superseded by [0019](0019-the-rebuild.md)
- **Date:** 2026-12-15
- **Decided by:** the maintainer, on 2026-12-15, in [#472](https://github.com/Ulef1005/wandbild/issues/472): re-tag for the tags added since the last run by default, or for selected pictures; a setting decides whether the AI's earlier tags are only added to or replaced; his own tags are never removed; cards tagged before this change count as his.

## Context

A new tag cannot reach the pictures already in the vault unless the owner tags them by hand. The art import already asks an AI provider about each picture, with a monthly cap, a pause and a resume. A card holds `words` and `also` only, so it cannot tell which tags the AI set and which the owner set, and "replace the AI's tags, keep mine" cannot be computed.

## Options considered

1. **A second queue and worker for re-tagging.** Two runs would compete for the cap and the provider.
2. **A re-tag is an import job** (`imports` row with `source = 'retag'`, one item per card), run by the same worker, with its own run function.
3. **Treat every tag as the owner's** and never replace: no setting, no record.

## Decision

Option 2.

- **The job.** `wandbild/retag.py` makes the `imports` row and its items (the item's `name` is the card id) and `imports._run` hands such a job to it. The tags to ask about and the mode are kept beside the job in `imports/<id>/retag.json`. The cap, the pause reasons (plus `stopped`), resume and the single worker are the import's. One re-tag may be open at a time. Re-tag jobs are not in the import's recent list.
- **The question.** Each picture goes through `tagging.propose(..., retag=True)`: the same 1024 px EXIF-free JPEG as the import, the fixed prompt and the tag list asked about, nothing else. An empty answer is valid. The run writes `words`, `also` and `ai_tags` only.
- **The record.** A card the AI tagged carries `ai_tags`, the tags it set. The import writes it, a re-tag extends it, a hand edit, a rename, a merge and a removal keep it right. A card without it counts all its tags as the owner's. No migration: unknown card fields pass `check_card`.
- **The setting.** `RETAG_MODE` is `add` (default) or `replace`; `replace` removes only tags that are in `ai_tags`, were asked about in this run and no longer fit, and never leaves a card without a tag in `words`. `RETAG_LAST` holds the newest tag a finished run covered, so the next run starts after it.

## Consequences

- A re-tag costs what an import costs per picture and stops at the same cap.
- Pictures from before the record are only ever added to, in either mode, until they are tagged by the AI again.
