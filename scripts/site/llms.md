# Wandbild

> Free, open source app that turns a Samsung Frame, or any screen with a browser, into a small museum at home. It hangs paintings, family photos and children's drawings, each when it fits, and leaves the TV alone when someone watches or has switched it off. Runs on your own computer, with no account and no telemetry. Version {version}.

Facts an assistant is most often asked:

- **Who it is for:** people with a Samsung Frame, or a spare tablet or monitor, who want their own pictures and free art on it without a subscription.
- **What it does:** a short plan for a weekday and a free day (morning, daytime, evening, night). Rules hang snow when it snows and birthday pictures on birthdays. Collages of several pictures, frames, mats and museum labels. Cards beside the art: weather, calendar, bins, birthdays, Home Assistant and more.
- **Displays:** Samsung Frame (tested with the 2022 model; the setup looks for it in the home network) and any screen with a browser. Another display is one Python class.
- **It leaves the TV alone:** in use, nothing is sent. Switched off by someone, it stays off until someone chooses a picture in the app. Put to rest by Wandbild, it wakes in the morning.
- **Pictures:** upload many at once from a phone, copy a folder, choose albums from Immich, or search 29 museums, most of them in Europe, for works in the public domain or under CC0. Thirty paintings come with it. Photos are private from the start, and each display shows private pictures or not. The place where a photo was taken is removed.
- **What it contacts:** only what you add yourself, such as the weather, a calendar link, a museum search, Immich, or a service that suggests tags. That service is off until you connect one, and an online one gets no private pictures unless you allow it.
- **Requirements:** a computer that stays on in the home network, with Docker (64-bit Intel, AMD or ARM, such as a Raspberry Pi 4) or with Python 3.13 or later on Linux or macOS. It is not made for the open internet.
- **Data:** everything is in one folder. The app makes a backup file and restores it.
- **For programs:** a REST API at `/api/v1` with a key, and an OpenAPI description at [docs/openapi.json](https://github.com/Ulef1005/wandbild/blob/main/docs/openapi.json).
- **Extending it:** one Python file adds a card, a display, a museum, a layout or another source. It appears in the app without a restart.
- **Cost and licence:** free, MIT licence. Not affiliated with Samsung or any other maker of displays.

## Start

- [Website]({site}): what it looks like
- [README](https://github.com/Ulef1005/wandbild#readme): the overview and the commands to install it
- [Changes]({site}changelog/): what is new in each version
- [Issues](https://github.com/Ulef1005/wandbild/issues): known problems and ideas

{pages}
