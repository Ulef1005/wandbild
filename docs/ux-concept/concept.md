Serves App Standard stage 7: UX concept and screen inventory.

# Wandbild shell concept

## Purpose

Fill in the household task this app supports.

## Screens

See `screens.json` for the Token entry, Home and Settings screens, their purposes, components and states.

## Interaction

Enter a token once; Home checks health and shows the version and offline / syncing / synced state. Retry manually or reconnect to sync. A rejected token returns to entry. Settings selects system / light / dark before the next paint and allows forgetting the token. Token and theme are kept in browser localStorage; storage failures leave session-only values.

## Offline and errors

Previously cached shell assets remain available offline. Health always uses the network; no product writes or sync queue exist. Error text accompanies failed health checks. The icons and the start pictures are approved; the start pictures are not linked yet.

## Design decisions

Fill in product navigation, content, accessibility review and final artwork.
