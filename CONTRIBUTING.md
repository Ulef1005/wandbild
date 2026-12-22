# Contributing to Wandbild

Thank you for helping. Wandbild is maintained by one person in spare time, so this page says what helps most and what to expect.

## Report a bug or suggest a feature

Ideas and bugs: open an issue with a form; it is triaged into a milestone or answered.

- **Bug:** what happened, what you expected, the steps, the version and the display type, and logs with personal data removed.
- **Idea:** the job, not only the feature: *"When ___, I want ___, so that ___."*, why it matters, and the alternatives.
- **New display or plug-in:** the device or service, a link to its API or documentation, and whether you would build it.
- **Security problems:** do not open an issue; see [SECURITY.md](SECURITY.md).

Never put personal data in an issue: no real records, addresses, host names or keys. Use sample data in screenshots.

New issues get the `needs-triage` label and land in the **Ideas and bugs** milestone's triage, which runs weekly. Triage adds the maintainer's part as a comment: for a bug, whether it was reproduced, the cause, the fix, the test and any UI design; for an idea, what exists, the decisions, the proposed design, the UI design, facts still to confirm and what is out of scope. The issue is marked `approved` once scope and decisions are settled. The open milestones show the order.

## Where you can help

- **Open for pull requests:** plug-ins ([Add a plug-in](docs/developer/plugins.md)), display adapters ([Add a display](docs/developer/displays.md)), docs, translations and tests. [Most wanted plug-ins (#93)](https://github.com/Ulef1005/wandbild/issues/93) lists what people ask for.
- **Ask in an issue first:** the engine, the API contract, sign-in, secrets and storage.
- **Maintainers only:** releases ([RELEASING.md](RELEASING.md)), deploys and the CI gates.

Pull requests written with an AI coding assistant are welcome under the same checks and review. You answer for the code you send, so read it first.

## Contributions that are welcome

- Bug fixes with a test that fails before the fix.
- Anything larger, or anything that changes a screen: open or comment on an issue first, so the design can be agreed before you write code. [`design/BRAND.md`](design/BRAND.md) says how Wandbild looks and why.

Wandbild stays simple: four places in the app, one plan, one folder of data. A feature that needs a fifth place will not be added, and neither will one that makes an account or an online service necessary. An online service may be offered when it is off from the start, says what leaves the house, and nothing else depends on it.

## Set up and run the checks

You need Python 3.13 or later.

```sh
python3 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
.venv/bin/python -m playwright install chromium
APP_VENV=.venv bash scripts/check.sh
```

`scripts/check.sh` is the gate, here and on GitHub: the tests, the files the web app keeps offline, the contrast of the colours, the website with its links, the docs and a scan for secrets. It needs [gitleaks](https://github.com/gitleaks/gitleaks#installing). On your machine it leaves the tests out unless you add `APP_LOCAL_TESTS=1`.

Tests use invented data and cannot reach the network. Never add a fixture taken from real data.

After a change to a screen, take the pictures of the docs again: `python scripts/screenshots.py today` for one page, without a name for all.

## Pull requests

Every change goes through a pull request. Fork the repo, make a branch from `main`, and open the pull request against `main`; the maintainer reviews it and merges it once the `check` run is green. Before each push, `APP_VENV=.venv APP_LOCAL_TESTS=1 bash scripts/check.sh` is green on your machine.

- One concern per pull request: one feature, or one batch of related fixes (same issue, review round or area) with a commit per fix. Unrelated changes go in separate pull requests. With tests, `scripts/check.sh` green before the push, and the `check` run green on the latest commit before the merge.
- A draft pull request runs no check; marking it ready starts the one run.
- A change of the database goes in a new migration at the end of the list in `wandbild/db.py`, never in an edit of an old one.
- After a change of a route, run `python -m wandbild openapi > docs/openapi.json`.
- Write commit messages that say what changed and why.
- **A squash merge keeps the trailers in its own message.** GitHub builds the squash commit from the pull request title and body, and the checks read that commit on `main`. Put every trailer the pull request's commits carry (`Docs: none, <reason>`, and an app's own trailers such as `Rendered: passed`) at the end of the squash message body when you merge, by hand if need be.

### What review checks in a plug-in

- Every request goes through `home`, which limits time and size.
- No secret is printed, logged or put in the sample; every sample value is invented.
- A link or value that lets someone in is a `secret` setting, and it travels over `https`, or over plain `http` only within the home network.
- `python -m wandbild check` finds nothing.

## Licence of contributions

Wandbild is MIT-licensed. By submitting a contribution you agree that it is licensed under the same [MIT licence](LICENSE) as the project (inbound = outbound). No sign-off or CLA is required.

## Conduct

Everyone taking part follows the [Code of Conduct](CODE_OF_CONDUCT.md).
