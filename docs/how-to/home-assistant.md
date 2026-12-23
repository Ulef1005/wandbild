---
audience: user
verified: 0.10
---

# Use Wandbild in Home Assistant

Each display appears in Home Assistant by itself, with what it shows and why. Dashboards and automations can use it. You need Home Assistant 2026.10 or newer, and no message broker.

## Add it

1. In Wandbild, open **Setup**, **Your home**, and create a **Key for programs** with **Make a key**. All your programs share this one key, and a new key ends the old one.
2. Copy the folder `custom_components/wandbild` from [this repository](https://github.com/Ulef1005/wandbild) into the folder `custom_components` beside your Home Assistant `configuration.yaml`. With [HACS](https://hacs.xyz/), add the repository as a custom repository of the type **Integration** instead.
3. Restart Home Assistant.
4. Open **Settings**, **Devices & services**, **Add integration**, and choose **Wandbild**.
5. Enter the address of Wandbild, such as `http://192.0.2.10:9100`, and the key.

## What each display has

| Entity | Shows or does |
| --- | --- |
| **On the wall** | The picture that hangs there now |
| **Status** | Showing, in use, waking up, resting, off, left alone, no answer, problem, paused, or not connected. Its attributes name the moment and what comes next. |
| **Picture** | The title. The artist, the date, and the tags are attributes. |
| **Reason** | Why this picture hangs there |
| **Another picture** | Hangs another one for the rest of the moment |
| **Go dark** | Makes the display dark until you press **Back to the plan** |
| **Back to the plan** | Ends what you chose by hand |

A display that's in use stays as it is, whichever button an automation presses.

!!! warning "Private pictures"
    Everyone who can sign in to your Home Assistant can see what hangs on the wall there, private pictures too. They can also press the buttons.

## Go dark when everybody has left

```yaml
triggers:
  - trigger: state
    entity_id: zone.home
    to: "0"
actions:
  - action: button.press
    target:
      entity_id: button.living_room_go_dark
```

Press **Back to the plan** in a second automation when somebody comes home.

## When something is wrong

- **Home Assistant asks for the key again:** somebody created a new one in Wandbild. Enter the new one.
- **All entities are unavailable:** Wandbild does not answer. Open its address in a browser.

To show values from Home Assistant on a display instead, add a [Home Assistant card](cards.md).
