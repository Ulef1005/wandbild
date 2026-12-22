---
audience: user
verified: 0.10
---

# Update Wandbild

Your pictures, your plan, and your settings stay. Wandbild brings its database up to date by itself at the first start.

## Before you update

[Download a backup](backup.md#download-a-backup). An older version can't open the data of a newer one, so the backup is the way back.

## Update

With Docker, in the folder of `compose.yaml`:

```sh
docker compose pull && docker compose up -d
```

With Python and Git:

```sh
cd ~/wandbild
git pull
.venv/bin/pip install -r requirements.txt
.venv/bin/python -m playwright install chromium
sudo systemctl restart wandbild
```

If you use [Home Assistant](home-assistant.md), update the integration, too, and restart Home Assistant.

## Go back

1. Install the older version again. With Docker, write its number into `compose.yaml` in place of `latest`.
2. Give it an empty data folder. With Docker, change `wandbild:/data` to `wandbild-back:/data`, and add a line `wandbild-back:` under the last `volumes:`. With Python, stop Wandbild and rename the data folder. What the newer version saved stays where it is.
3. Start Wandbild, and [restore the backup](backup.md#restore-a-backup) that you made before the update.

## What changes

| Version | What you should know |
| --- | --- |
| 0.10 | The first release. If you ran an earlier copy of the repository, it had no backup yet: stop Wandbild and copy its whole data folder before you update. |
