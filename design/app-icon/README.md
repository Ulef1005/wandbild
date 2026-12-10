# Wandbild app icon

The Home Screen icons, the favicon and the light and dark start pictures (1170 × 2532). Approval BA02 is quoted in the pull request that brought it in; the rules are in [../BRAND.md](../BRAND.md) § 2. `../sources/logo/build.cjs` renders every file here from the logo's drawing, never by hand.

`web/index.html` links the favicon, the Home Screen icon and the start pictures, and `web/manifest.webmanifest` names the icons with the maskable one. `tests/test_brand.py` checks both, and `../sources/check.cjs` compares every file here with its source.
