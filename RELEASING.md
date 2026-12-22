# Releasing Wandbild

A release is a tag `vX.Y.Z` on `main`. The tag builds the container image, tries it out on both architectures, and publishes it. The tag comes last: everything above it is on `main` and green first.

Only the maintainer tags. Never move a published tag and never make it again. Fix the fault on `main` and release the next patch.

## Once, before the first release

- [ ] The repository variable `IMAGE_PUBLISH` is `true` (Settings, Secrets and variables, Actions, Variables). Without it, a tag builds and tests, and publishes nothing.
- [ ] Right after the first publish, the package `wandbild` is made public: its page on GitHub, Package settings, Change visibility. GitHub creates a new image as private, and `docker pull` fails for everyone else until then. This can't be undone.

## 1. Decide

- [ ] The number: a patch for fixes, a minor for new functions, a major when something people rely on breaks. The first release is the first tag; the older numbers in the changelog were never tagged.
- [ ] The issues of the milestone are closed or moved.
- [ ] `main` is green: `check`, `image`, `home-assistant`, CodeQL.
- [ ] Database: a new step in `STEPS` of `wandbild/db.py` means that the way back is a backup. Say so in the upgrade guide.

## 2. Try it with real data

- [ ] Start the new version on a copy of a real data folder from the last release, with `APP_NO_ENGINE=1` and without its displays, so it can't reach a TV. Compare the number of pictures, tags, moments, rules and cards before and after.
- [ ] Make a backup of that copy and restore it into an empty folder.

## 3. Write

- [ ] `docs/how-to/upgrade.md`: one row for the release.
- [ ] Each new function has a guide.
- [ ] A screen that changed has new pictures: `python scripts/screenshots.py`. Look at each one.
- [ ] No private data in the tree, the issues and the pull requests since the last release: names, addresses, host names, real calendars, pictures that aren't free.

## 4. The release pull request

One pull request, "Release X.Y.Z", with only numbers and text. Its merge publishes the website.

- [ ] `__version__` in `wandbild/__init__.py`, and the same number in `custom_components/wandbild/manifest.json`. A test compares them.
- [ ] `docs/openapi.json` again: `python -m wandbild openapi > docs/openapi.json`.
- [ ] In `CHANGELOG.md`, "Next version" becomes "X.Y.Z, day month year".

## 5. Tag

- [ ] Tag the merge commit and push the tag: `git tag vX.Y.Z <commit> && git push origin vX.Y.Z`.
- [ ] The `release` run is green, and its first job says "published: true". If the variable was forgotten, set it and start the workflow by hand with the existing tag.
- [ ] Make a GitHub release from the tag, with the changelog section and the known limits as its text. No workflow does this. HACS offers people the versions that have one.

## 6. Check what people get

- [ ] Signed out of GitHub's registry (`docker logout ghcr.io`), `docker pull ghcr.io/ulef1005/wandbild:X.Y.Z` works on an Intel or AMD computer and on an ARM one.
- [ ] `gh attestation verify oci://ghcr.io/ulef1005/wandbild:X.Y.Z --owner Ulef1005` passes.
- [ ] With only `compose.yaml` in an empty folder, `docker compose up -d` leads to the page that asks for a password.
- [ ] The first steps of the README work on a computer that never had Wandbild.
- [ ] The website shows the new texts and pictures.
- [ ] Each issue that the release closes says so.
