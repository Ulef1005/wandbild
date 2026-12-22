# Security policy

## Reporting a vulnerability

Please report security problems privately: open the repository's **Security** tab and choose **Report a vulnerability**. Do not open a public issue.

Include what you found, how to reproduce it, and the version or commit you tested. You will get a first answer within 14 days. Once a fix is released, the report is published as an advisory with credit to you, unless you prefer otherwise.

## Supported versions

Only the latest release is supported. Fixes are not backported.

## Scope and deployment notes

Wandbild is a self-hosted app meant for a home network or a VPN. Reports are welcome for the app's own code: signing in, the API, file handling and add-ons that ship with it.

What to know when you run it:

- Everyone at home shares one password. The first one can be set only from the home network, so set it right after you start Wandbild.
- The key for programs is shown once and stored only as a hash. It can do everything that you can do in the app; changing the password also needs the old one.
- The address of a web screen works without a password and shows that one wall, with private pictures if you allow them there. Treat it like a key.
- Links, tokens and keys for cards, photo albums, Home Assistant and tagging services are encrypted with a key file in the data folder. The pairing of a TV is a file beside it. Whoever has the whole folder has them all.
- A backup is that folder in one file and is **not encrypted**. [What is in it, and how to lock it](docs/how-to/backup.md#what-is-in-the-file).
- A tagging service is off until you connect one. An online one gets small copies of your pictures, private ones only if you allow it.
- Add-ons are not sandboxed. Add only files that you have read or trust.
- Keep Wandbild off the internet: use a VPN, or a reverse proxy with HTTPS inside your network.
