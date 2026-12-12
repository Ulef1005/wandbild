---
audience: developer
verified: 0.1
---

# Build a plug-in with an AI coding assistant

A Wandbild plug-in is small and has a fixed shape, so a coding assistant such as Claude Code, Copilot or Cursor can write most of one. This page gives you a prompt to paste and the checks that tell you the result is right. Pull requests written with an AI assistant are welcome under the same checks and review as any other.

## Before you start

1. Fork and clone the repository, and set it up as in [CONTRIBUTING](https://github.com/Ulef1005/wandbild/blob/main/CONTRIBUTING.md).
2. Pick a plug-in. [Most wanted plug-ins (#93)](https://github.com/Ulef1005/wandbild/issues/93) lists the ones people ask for. Comment on its issue so nobody builds it twice.
3. Find the data source's API and read its terms. Stop if they forbid this use.

## The prompt

Open your assistant in the repository and paste this, with the three lines at the top filled in:

```text
Plug-in id: <lower case, for example moon_phase>
Data source: <the API's documentation URL, or "none: computed locally">
What it shows: <one sentence, for example "today's moon phase and the date of the next full moon">

Build a Wandbild plug-in for the above. Follow the contract exactly:

1. Read docs/developer/add-a-plugin.md and docs/adr/0013-plugin-and-display-contract.md first.
2. Copy wandbild/plugins/_template/ to wandbild/plugins/<id>/ and fill in plugin.json:
   id = the folder name; settings with key, label, help, type and default; a secret
   setting has no default; hosts lists every host fetch calls; sizes; interval in
   seconds; author = my GitHub handle.
3. Write fetch(settings, now) in __init__.py. Read settings by key. Put the one call
   to the source in a module-level function that uses wandbild.plugins.http.request
   with a label and a timeout, and the parsing in
   a pure function. Return a dict; raise on any failure, never return partial data.
4. Write invented data of the same shape to sample.json. Never real personal data.
5. Copy tests/test_template_plugin.py to tests/test_plugin_<id>.py. Replace the call
   to the source with monkeypatch; no test may reach the network. Test the parser
   against a saved example response, and test that a bad answer raises.
6. Run .venv/bin/pytest tests/test_plugin_<id>.py tests/test_plugins.py and fix every
   failure. Then run scripts/check.sh.
7. Do not change any file outside wandbild/plugins/<id>/ and tests/test_plugin_<id>.py.
```

## Check the result yourself

The assistant's summary is not the check. Before you open a pull request:

1. Run `.venv/bin/pytest tests/test_plugin_<id>.py tests/test_plugins.py`. `tests/test_plugins.py` loads every plug-in strictly and names any wrong manifest field.
2. Run `scripts/check.sh`.
3. Read `fetch` yourself. Every host it calls is in `hosts`, every call has a timeout, and no secret is printed or logged.
4. Read `sample.json`. Every value is invented.
5. Start the app and open `/api/v1/preview/plugins/<id>?source=sample`. It shows the sample.

## Open the pull request

Say in the pull request which assistant you used and what you checked by hand, such as one live fetch against the real source. Review treats the code like any other: it must meet the contract, and you must be able to explain it.
