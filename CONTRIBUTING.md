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

## Contributions that are welcome

- Bug fixes with a test that fails before the fix.
- Anything larger, or anything that changes a screen: open or comment on an issue first, so the design can be agreed before you write code. Screens follow the design reference in `design/`. The design click-through in `design/site/` is generated: after changing a frame or a wireframe, run that frame's builder first (`design/sources/README.md` lists them), then `node design/sources/site/build.cjs <path to playwright>`, and commit the result; `node design/sources/check.cjs <path to playwright>` checks that it is current.

Out of scope: fill in what this app will not do.

## Set up and run the checks

You need Python 3.13.

```sh
python3.13 -m venv .venv
.venv/bin/pip install -r requirements-dev.txt
APP_VENV=.venv bash scripts/check.sh
```

`scripts/check.sh` is the gate. On GitHub it runs the test suite, the precache check, the design-token provenance check, the design gate, the docs site and docs checks, and the workflow runs one gitleaks scan. On your machine it runs the same checks and a gitleaks scan (the gate fails without [gitleaks](https://github.com/gitleaks/gitleaks#installing)), but leaves the test suite to the pull request's check when the repository's origin is GitHub (`APP_LOCAL_TESTS=1` runs it locally anyway). Tests use synthetic data only and block network access; never add a fixture taken from real data.

## Pull requests

**Until the first deploy (milestone D), changes land straight on `main`, without a pull request.** Before each push, `APP_VENV=.venv APP_LOCAL_TESTS=1 bash scripts/check.sh` is green on your machine and the change is reviewed; the `check` run on `main` confirms it, and a red run is fixed before anything else. Dependabot's version updates are paused for the same time. From that deploy on, every change goes through a pull request under the rules below.

- One concern per pull request: one feature, or one batch of related fixes (same issue, review round or area) with a commit per fix. Unrelated changes go in separate pull requests. With tests, `scripts/check.sh` green before the push, and the `check` run green on the latest commit before the merge.
- A draft pull request runs no check; marking it ready starts the one run.
- Schema changes go in a new forward migration, never in an edit of an old one.
- Keep `docs/contract.md` in step with any API change.
- Write commit messages that say what changed and why.
- **A squash merge keeps the trailers in its own message.** GitHub builds the squash commit from the pull request title and body, and the checks read that commit on `main`. Put every trailer the pull request's commits carry (`Docs: none, <reason>`, and an app's own trailers such as `Rendered: passed`) at the end of the squash message body when you merge, by hand if need be.

## Licence of contributions

Wandbild is MIT-licensed. By submitting a contribution you agree that it is licensed under the same [MIT licence](LICENSE) as the project (inbound = outbound). No sign-off or CLA is required.

## Conduct

Everyone taking part follows the [Code of Conduct](CODE_OF_CONDUCT.md).
