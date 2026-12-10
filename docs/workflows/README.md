# Optional workflows

`.github/workflows/check.yml` runs for every app. The two workflows here are copied into `.github/workflows/` only when the app has what they need; until then they would fail on every push.

| File | Copy it when | Also needed |
|---|---|---|
| `docker.yml` | the app ships a `Dockerfile` (a container app promoted by image retag) | a `docker` entry in `.github/dependabot.yml`; the smoke test's health URL and the `setup` entrypoint adjusted to the app |
| `pages.yml` | the repository is public (every app has the builder, `scripts/build_site.py` writing `_site/` with the user docs under `docs/`) | Settings → Pages → source "GitHub Actions"; the deploy job runs only once the repository is public |

Both are Brick Work's workflows as of 2026-10-19, with the app-specific values replaced by placeholders or comments. Keep the actions pinned by commit SHA; Dependabot updates them.
