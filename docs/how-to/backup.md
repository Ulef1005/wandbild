---
audience: user
verified: 0.10
---

# Back up and restore

A backup is one file with your pictures, your settings, and your own add-ons. You need it to move Wandbild to another computer, or after a disk has failed.

!!! warning "Keep the file safe"
    The file is not encrypted. Whoever has it can see your private pictures and use [the keys in it](#what-is-in-the-file).

## Download a backup

1. Open **Setup**, then **Your home**.
2. Under **Backup**, select **Download a backup**.
3. Enter your password and select **Download**.

Wandbild goes on while it writes the file. The download needs free room on the server's disk only for the database copy. The command-line backup checks the disk of the file it writes for the database and all your pictures. When there is not enough room, Wandbild says so before the file starts. Each download needs its own password: the link it gives works once.

## Lock the file

Before you copy a backup to a place that others can reach, encrypt it. On most Linux computers, `gpg` is already there:

```sh
gpg --symmetric wandbild-2026-12-22.tar
```

It asks for a password and writes `wandbild-2026-12-22.tar.gpg`. Then delete the file without a lock. This command opens it again:

```sh
gpg --output wandbild-2026-12-22.tar --decrypt wandbild-2026-12-22.tar.gpg
```

## What is in the file

Besides your pictures, the plan, and the settings, the file holds these keys. If a stranger gets the file, treat them as known and renew them:

| Key | Where to renew it |
| --- | --- |
| Your password, not readable but open to guessing | **Setup**, **Your home** |
| The key for programs, not readable | **Setup**, **Your home** |
| The access token for Home Assistant | In Home Assistant, in your profile under **Security** |
| The API key for Immich | In Immich, under **Account Settings**, **API Keys** |
| The API key of a service that suggests tags | At that service, for example in the Claude Console |
| Secret links of calendars and bins, and addresses of web data | Where you got the link |
| The pairing with a Samsung Frame | On the TV, in the device connection manager. Remove Wandbild there, then select **Connect again** |
| The address of a web screen | Remove the display in Wandbild and add it again |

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
