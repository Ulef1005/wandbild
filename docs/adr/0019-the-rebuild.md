# 0019. The rebuild: four places, one plan, one file for each add-on

- **Status:** accepted
- **Date:** 2026-12-22
- **Decided by:** the maintainer, who asked for a rebuild with full freedom to redo everything; the scope is in [#532](https://github.com/Ulef1005/wandbild/issues/532)

## Context

The development version could do much and was too complicated to use: day types, slots, templates, designs, exceptions, callers and roles, each with its own page. A plug-in was a folder with a manifest. Nobody but the maintainer ran it, so nothing had to stay compatible.

## Options considered

1. **Simplify page by page.** Keeps the data and the code; keeps the many concepts, too.
2. **Start again from the essentials.** Costs the work of a rewrite; every concept has to earn its place.

## Decision

Option 2. These points bind future work:

- **Four places:** Today, Day, Art and Setup. A new function goes into one of them or is not built.
- **One plan:** two kinds of day, each a list of moments. Special days, rules, the moment and the season choose the picture, always in this order, and the reason is shown.
- **Leave it at that:** a display is asked before every action. In use, switched off by someone or not sure means that nothing is sent. No setting and no program can override "in use".
- **An add-on is one Python file** that imports only `wandbild.kit`. Settings, form, sample and schedule are declared in the decorator. Add-ons run with the rights of the app; the person who can write into the data folder is trusted.
- **One password for the home, one key for programs.** No roles.
- **Pictures are private when they arrive,** and the place where a photo was taken is never stored.
- **No AI service is needed.** Facts come from the file, from the museum or from the person.
- **No data of the development version is migrated.**

## Consequences

Easier: first run, plug-ins, displays, docs. Gone: roles, the template editor, AI tagging, the import from Immich, alerts by Telegram, the picture of a Home Assistant dashboard. Each can come back as an add-on or in one of the four places when someone needs it.

[0001](0001-stack-for-tv-and-views.md), [0011](0011-api-first.md) and [0015](0015-secrets-encrypted-with-a-key-file.md) still hold.

## Links

Replaces 0007, 0009, 0013, 0014, 0016, 0017 and 0018. Issues [#532](https://github.com/Ulef1005/wandbild/issues/532) and [#526](https://github.com/Ulef1005/wandbild/issues/526).
