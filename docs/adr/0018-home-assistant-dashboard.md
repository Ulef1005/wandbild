# 0018. A Home Assistant dashboard on the TV

- **Status:** proposed
- **Date:** 2026-12-15
- **Decided by:** open: the maintainer decides slice 29-4b after this spike ([#29](https://github.com/Ulef1005/wandbild/issues/29))

## Context

The wish is a Home Assistant (HA) dashboard as a screen of the plan. The spike (slice 29-4a) answered two questions with a fake HA and the real Chromium of the render child:

- **What the render child can reach today.** It opens a composed `file://` page with JavaScript on and no request blocking. A page that asks for an address on the local network gets the answer: in the spike a script and an iframe in a composed page both reached a server on a private address. Nothing a plug-in can write into a page today reaches the renderer unchecked (the design check allows no script, no URL and no external reference), so this is a property of the child to keep in mind, not a hole today.
- **How a dashboard gets its login.** HA's web frontend keeps its login in the browser's `localStorage` (`hassTokens`). A browser context that sets that value before any page script runs shows the dashboard logged in (spike: 0.12 s to a drawn page against the fake; a real dashboard takes seconds). Without the value the page stays at the login. The fake follows the documented frontend behaviour; it was not run against a real HA, which needs Ulf's instance: unverified there, in particular the token's refresh and the frontend's WebSocket.
- **What a request filter does.** A route filter on the browser context that lets only the HA origin through stopped a request to any other host (spike). HA's frontend also opens a WebSocket to the same origin; the filter has to cover WebSocket requests, which is to be checked on a real HA.

## Options considered

1. **A picture from HA's own API.** Use an HA camera or image entity (`/api/camera_proxy/<entity>`, `/api/image_proxy/<entity>`): the app asks with the token, gets a JPEG, shows it as a picture block. No browser, the token stays in the app process, no new attack surface. Gives only what HA can draw as an image entity (a camera, a Lovelace picture card is not one).
2. **A screenshot of the dashboard** in a new render mode: Chromium opens the HA dashboard URL, the token is set in `localStorage` before the first script, only the HA origin may be requested, the child gets the token on its standard input (never on the command line, where `ps` shows it), a fixed viewport, the existing 60 s kill, the picture file 0600 as today. Gives the dashboard exactly as in HA, at the cost of running HA's frontend code inside the renderer and of a token that is a full login of its HA user.
3. **Draw the values ourselves** from HA's states with an HA plug-in and a design of ours (the designs of #27). No browser trust problem; a dashboard of Wandbild, not HA's.

## Recommendation

Start with option 1 if the wish is a camera or one picture; option 3 for values; option 2 only if the dashboard must look exactly as in HA. If option 2: a separate HA user that sees only that dashboard (HA has no token scoped to one dashboard, so the user's rights are the limit), the connection check of the Settings (private address allowed, as decided for ready-made plug-ins), the filter and the standard-input hand-over above, and a test with the fake HA of the spike.

## Decision

Open.

## Consequences

If option 2 is chosen: a second render mode next to the `file://` one, a secret for the token, one more thing the Plug-ins page shows, and a check against a real HA before the slice is accepted. If options 1 or 3: no change to the render child.

## Links

- [#29](https://github.com/Ulef1005/wandbild/issues/29), [0012](0012-plugin-contract.md) and [0013](0013-plugin-and-display-contract.md) (plug-ins), [0015](0015-secrets-encrypted-with-a-key-file.md) (secrets)
