# 0001. How Wandbild talks to the TV and makes its views

- **Status:** accepted
- **Date:** 2026-12-08
- **Decided by:** the maintainer, after a research milestone

## Context

A research milestone compared the known apps for the Samsung Frame and tried the important steps on a real TV. The preview pane, the engine and every screen depend on how a view is made and how it reaches the TV.

## Options considered

1. **An own app** with the library `samsungframetv`, and views as HTML pages that Chromium turns into pictures. It has to be maintained, but it can combine all the TV's channels, and one page serves both the preview and the TV.
2. **An existing app.** Ready now, but none covers all channels, and none handled the tested TV's firmware.
3. **Building on a larger existing project.** It has a weekly plan, layouts and presence, but is much larger than needed, uses a different library and never returns to the TV's own art.
4. **Drawing the pictures in Python with Pillow** instead of Chromium. No browser on the server, but every layout rule is written by hand and the preview is only a finished picture.

The recommendation was option 1, because its parts worked on the tested TV and server.

## Decision

Option 1. In detail:

- **Pictures on the TV:** `samsungframetv`, starting with 4.2.0, over the home network.
- **Power and state:** the TV's IP Remote interface through the same library. Art mode is never switched over IP Remote, only over the art channel.
- **Views:** HTML pages laid out at 1920×1080, rendered to 3840×2160 by Chromium on the server. Text is at least 36 px in the page.
- **Data on the screens:** from plug-ins, one per data source, which the server runs and caches. The first reads a data file that another display on the same network already produces.
- **Presence, later:** a radar presence sensor through Home Assistant, with the TV's own motion timer as a fallback.

## Consequences

- The preview pane shows the same HTML pages the TV gets.
- The app needs its own pinned Chromium on the server.
- The library is LGPL-3.0: Wandbild uses it unmodified, as a dependency.
- A data source belongs to another service, so each plug-in has to notice when its data is missing, old or changed.
- The app deletes only pictures whose ids it saved, and changes nothing while the TV's state is unknown.
