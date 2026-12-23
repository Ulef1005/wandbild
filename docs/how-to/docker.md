---
audience: user
verified: 0.9
---

# Install Wandbild with Docker

This guide starts Wandbild on a home server or a NAS with one Compose file. The image has everything in it, also the browser that draws the pictures. It runs on 64-bit Intel, AMD, and ARM computers, such as a Raspberry Pi 4 or 5.

!!! note

    The image is published with the first release, which is not out yet. Until then, put the file into a copy of the repository and run `docker build -t ghcr.io/ulef1005/wandbild .` first.

## Start it

1. Make a folder, and put [compose.yaml](https://github.com/Ulef1005/wandbild/blob/main/compose.yaml) into it.
2. Change `TZ` in the file to your time zone, for example `Europe/Berlin`. Your plan for the day follows this clock.
3. Start Wandbild in the folder:

    ```sh
    docker compose up -d
    ```

4. Open `http://<your server>:9100` and choose a password. Do this right away: until then, everyone in your network could.

Next, [connect your Samsung Frame](samsung-frame.md). Wandbild calls the TV, so the container needs no special network. It must only reach the TV's address. The search for TVs often finds nothing from a container, so [enter the address yourself](samsung-frame.md#enter-the-address-yourself).

## Where your pictures are

Everything is in the volume `wandbild`, which is the folder `/data` in the container. To use a folder of your own instead, change the line under `volumes`:

```yaml
    volumes:
      - /path/to/wandbild:/data
```

Wandbild runs as the user 1000, not as an administrator. That user must be allowed to write to your folder:

```sh
sudo chown -R 1000:1000 /path/to/wandbild
```

Your own add-ons go into `plugins`, `displays`, and the other folders in there.

## On a Synology or Unraid

**Synology:** open **Container Manager**, **Project**, **Create**, and paste the file. With a shared folder instead of the volume, the user 1000 needs access to it. Or add `user: "1026:100"` below `image`, with the numbers that `id <your user>` prints.

**Unraid:** use the Compose Manager plug-in. For a folder in `appdata`, add `user: "99:100"` below `image`, and give that folder to the user 99.

## Use HTTPS

Put a reverse proxy in front of Wandbild, as in [Run Wandbild all the time](run-as-a-service.md#use-https). If the proxy runs on the same computer, change the port to `"127.0.0.1:9100:9100"`, so that only the proxy reaches Wandbild.

Do not open Wandbild to the internet. Docker can hide where a visitor comes from, so Wandbild can't always tell a stranger from someone at home.

## Back it up and update it

Follow [Back up and restore](backup.md) and [Update Wandbild](upgrade.md).

## Run a command

The commands of Wandbild work in the container too. This one sets a new password when nobody knows the old one:

```sh
docker compose exec wandbild python -m wandbild password
```
