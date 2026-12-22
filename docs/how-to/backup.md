---
audience: user
verified: 0.10
---

# Back up and restore

A backup is one file with your pictures, your settings, and your own add-ons. You need it to move Wandbild to another computer, or after a disk has failed.

!!! warning "Keep the file safe"
    The file is not encrypted. It holds your private pictures, your keys, and the pairing of your displays.

## Download a backup

1. Open **Setup**, then **Your home**.
2. Under **Backup**, select **Download a backup**.
3. Enter your password and select **Download**.

Wandbild goes on while it writes the file.

## Restore a backup

1. Install Wandbild. Its version must be the same as that of the backup, or newer.
2. Open **Setup**, then **Your home**, and select **Restore a backup**.
3. Enter your password and select **Choose the backup**.
4. Wandbild checks the whole file and says when it was made. Select **Restore** and confirm.
5. Wandbild starts again. Sign in with the password of that time.

Nothing changes when the file is broken, incomplete, or made by a newer version.

What was there before is moved to the folder `before-restore` in the folder that **Your home** names. The next restore deletes it, and you can delete it yourself when you are content.

Your own add-ons are programs, so a restore does not switch them on. They wait in the folder `restored-add-ons`. Look at them, then move them to the folders of the same name.

## Write a backup every night

This command also works while Wandbild runs. Give it a folder, and the file gets the date as its name:

```sh
.venv/bin/python -m wandbild backup ~/backups
```

It never writes over a file that is there. To delete old backups is up to you.

## Restore without the app

Stop Wandbild first:

```sh
sudo systemctl stop wandbild
.venv/bin/python -m wandbild restore ~/backups/wandbild-2026-12-22.tar
sudo systemctl start wandbild
```
