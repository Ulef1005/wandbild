# Architecture Decision Records

One file per decision that binds future work: the API contract, the data model, licence, scope, a dependency or a security rule. UI details and bug fixes do not get an ADR.

- **Write one** when the maintainer has made a decision that binds future work: copy [`0000-template.md`](0000-template.md) to `NNNN-kebab-title.md` with the next number and link it on the issue the decision affects. An issue whose work waits on a decision carries the label `waiting-on-ulf`.
- **Never edit an accepted ADR's decision.** To change it, write a new ADR and set the old one's status to "superseded by NNNN".

The public record starts with this snapshot and keeps the numbers of the private one, so the numbering has gaps; the other records stay in the private repository.

| # | Decision | Status | Date |
|---|---|---|---|
| [0001](0001-stack-for-tv-and-views.md) | How Wandbild talks to the TV and makes its views | accepted | 2026-12-08 |
| [0007](0007-data-model-and-engine.md) | Data model and engine | superseded by 0019 | 2026-12-09 |
| [0009](0009-no-crop-hint.md) | No crop hint; the chosen tagging model sets the utility flag and proposes Family friendly | superseded by 0019 | 2026-12-10 |
| [0011](0011-api-first.md) | API-first: every function is one versioned API route | accepted | 2026-12-10 |
| [0012](0012-plugin-contract.md) | Plug-ins: one folder per data source | superseded by 0013 | 2026-12-10 |
| [0013](0013-plugin-and-display-contract.md) | Plug-ins and display adapters: one folder, a manifest, a fixed interface | superseded by 0019 | 2026-12-10 |
| [0014](0014-callers-and-roles.md) | Callers and roles: a token per caller, kept as a hash | superseded by 0019 | 2026-12-12 |
| [0015](0015-secrets-encrypted-with-a-key-file.md) | Secrets: encrypted in the database with a key file | accepted | 2026-12-10 |
| [0016](0016-plan-day-types-and-templates.md) | Plan, day types and templates | superseded by 0019 | 2026-12-13 |
| [0017](0017-retag-and-ai-tags.md) | Re-tagging the vault and the record of the AI's tags | superseded by 0019 | 2026-12-15 |
| [0018](0018-home-assistant-dashboard.md) | A Home Assistant dashboard on the TV | superseded by 0019 | 2026-12-15 |
| [0019](0019-the-rebuild.md) | The rebuild: four places, one plan, one file for each add-on | accepted | 2026-12-22 |
