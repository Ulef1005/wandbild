---
audience: user
verified: 0.2
---

# Run Wandbild all the time

This guide is for an installation with Python and Git. With Docker, use [the Docker guide](docker.md) instead.

Wandbild then starts together with your Linux computer. The guide also covers HTTPS, backups, and updates.

## Start it with the computer

1. Create the file `/etc/systemd/system/wandbild.service`. Replace `pi` with your user.

    ```ini
    [Unit]
    Description=Wandbild
    After=network-online.target
    Wants=network-online.target

    [Service]
    User=pi
    WorkingDirectory=/home/pi/wandbild
    Environment=APP_HOST=0.0.0.0
    ExecStart=/home/pi/wandbild/.venv/bin/python -m wandbild
    Restart=on-failure

    [Install]
    WantedBy=multi-user.target
    ```

2. Start it:

    ```sh
    sudo systemctl enable --now wandbild
    ```

## Settings

Set these as `Environment=` lines.

| Name | Meaning | Default |
| --- | --- | --- |
| `APP_HOST` | The address to listen on. `0.0.0.0` means every device in the network. | `127.0.0.1` |
| `APP_PORT` | The port | `9100` |
| `APP_STATE` | The folder for pictures, settings, and your own add-ons | `~/.local/share/wandbild` |
| `APP_CHROMIUM` | A Chromium or Chrome to draw with, instead of Playwright's | none |
| `APP_JPEG_QUALITY` | The quality of the pictures sent to displays | `90` |

## Use HTTPS

Put a reverse proxy in front of Wandbild and leave `APP_HOST` at its default. With Caddy, two lines are enough:

```text
wandbild.example.org {
    reverse_proxy 127.0.0.1:9100
}
```

If the proxy keeps a log of addresses, treat that log as private. The address of a backup download holds a ticket that opens the backup for ten minutes.

Do not open Wandbild to the internet. To reach it from outside, use a VPN.

## Back it up

Download a backup in the app, or let the computer write one every night: [Back up and restore](backup.md).

## Update it

Follow [Update Wandbild](upgrade.md).

## Set a new password

When nobody knows the password anymore, set a new one on the server:

```sh
.venv/bin/python -m wandbild password
```
