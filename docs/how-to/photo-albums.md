---
audience: user
verified: 0.5
---

# Show albums from Immich

Choose albums on your Immich server, and Wandbild hangs their photos. When you add a photo to the album, it follows within the hour. When you take one out, it leaves the wall.

## Make a key in Immich

1. In Immich, open the settings of your account and add an API key.
2. Make a new key and call it `Wandbild`.
3. Give it only these permissions: `album.read`, `asset.read`, `asset.view`, and `asset.download`.
4. Copy the key. Immich shows it once.

With these permissions, the key can't change or delete anything.

## Choose the albums

1. In Wandbild, select **Setup**, **Photo albums**, and then **Immich**.
2. Enter the address of your server, such as `http://192.168.1.20:2283`, and the key. Select **Connect**.
3. Turn on the albums you want to see, and select **Save**.

Wandbild copies the photos, so the wall works when Immich is off. A large album takes a while the first time.

The photos are private. They hang only on displays where **Private pictures** is on. A photo that you had uploaded yourself before keeps its own setting.

## Decide when they hang

Each album becomes a tag: photos from the album "Lake House" get the tag Lake-house. Use it like any other tag:

- To see only these photos in the evening, open that moment under **Day** and choose the tag.
- To keep them out of a moment, add a custom rule. See [Let the weather and the calendar choose](rules.md).

Wandbild also adds the season in which the photo was taken.

## Good to know

- Wandbild leaves out videos, and photos in the archive, the locked folder, or the trash.
- It copies the newest 1,000 photos of each album. Photos that are already here stay while they are in the album. In a shared album, that includes the photos of other people.
- iPhone photos in HEIC format come as the JPEG that Immich makes. For the full size, turn on full-size images in the image settings of Immich.
- When you delete a photo in Wandbild, it doesn't come back, and it stays in Immich.
- When you delete a whole album in Immich, its photos stay in Wandbild until you change your choice.
