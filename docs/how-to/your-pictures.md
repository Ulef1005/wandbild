---
audience: user
verified: 0.2
---

# Add your own pictures

Add photos, drawings, and paintings from your phone or computer, and say what is on them. Wandbild then hangs them when they fit.

## Add pictures

1. Select **Art**, then **Add**.
2. If the same people are on all the pictures, open **Who or what is on all of them?** and add their names.
3. Select **Choose pictures** and pick as many as you like, or drop them on the page.

JPEG, PNG, and WebP pictures work. iPhones send their photos as JPEG when you pick them in the browser. A picture can have up to 60 MB.

![The Add pictures page on a phone, with a frame that says Photos, drawings, paintings, a button to choose them, and the Private switch.](../assets/img/add-phone-light.webp#only-light)
![The Add pictures page on a phone, with a frame that says Photos, drawings, paintings, a button to choose them, and the Private switch.](../assets/img/add-phone-dark.webp#only-dark)

New pictures are private. You decide for each display whether it may show private pictures: open it under **Setup**, **Displays**, and turn **Private pictures** off where guests look. Turn **Private** off for paintings and drawings that everyone may see.

## What Wandbild fills in

Wandbild reads the title, the artist, the date, and the keywords from the file. A photo also gets its season from the date. Every picture gets the tag Wide, Upright, or Square. Wandbild removes the place where a photo was taken and never stores it.

## Describe many at once

1. Open **New pictures** at the top of **Art**.
2. Select **Describe all**, or select **Select** and pick some of them.
3. Tap what fits: the season, the weather, the time of day, an occasion, people, or what the picture shows.

Every tap is saved for all the selected pictures. Select **Looks good** when you are done.

![Four drawings described together on a phone. The tag Mia is on, and tags for season, weather, time of day, and occasion are ready to tap.](../assets/img/describe-phone-light.webp#only-light)
![Four drawings described together on a phone. The tag Mia is on, and tags for season, weather, time of day, and occasion are ready to tap.](../assets/img/describe-phone-dark.webp#only-dark)

## Find and sort pictures

Under **Art**, search for a title, an artist, a person, or a tag, or tap a tag above the pictures. Under **Sort by**, choose the order:

| Order | Shows first |
| --- | --- |
| Newest first, Oldest first | The pictures you added last, or first |
| Title, Artist | A to Z; pictures without one come last |
| Shown last | What hung most recently |
| Not shown for longest | What never hung, then what hung long ago |
| Colour | Reds, then around the colour wheel, then the greys |

The order stays until you choose another one on this device.

## Say what is only in the background

A picture of a pool may have mountains far behind it. It is a picture of a pool, so it shouldn't hang when you ask for mountains.

1. Open the picture in **Art**.
2. Under **Only in the background**, tap the tag, such as Mountains.

The tag stays, so you still find the picture when you search. Rules and moments no longer choose the picture for it. When you have no picture of mountains at all, Wandbild hangs any fitting picture, and that can be the pool.

A custom rule with **Never these pictures** still counts every tag. **Adult**, the seasons, and the occasions are never only in the background.

## Cut off a border of paper

A scan of an old print often has blank paper around it, and you see it on the display as a border. Open the picture, then **How it hangs**, and choose a size under **Cut off the edges**. The preview shows the result. Your original stays as it is.

## Give one picture its own dates

A picture with its own dates hangs before all others when its day comes. This suits a wedding photo or a birthday drawing.

1. Open the picture.
2. Turn on **Only at a certain time of year**.
3. Set **From** and **To**.

When the dates span two weeks or less, Wandbild treats them as a special day.

## Add a whole folder

On the server, one command adds every picture in a folder and in the folders inside it:

```sh
.venv/bin/python -m wandbild add ~/Pictures/family
```

Pictures that Wandbild already has are skipped, so you can run the command again at any time.

## Find paintings in a museum

1. Select **Art**, **Add**, and then **From a museum**.
2. Search for an artist or one word, such as `Klimt` or `winter`. All museums are searched at once.
3. Tap the works you like, and then select **Add**.
4. Select **Show more** for the next works.

To leave a museum out, open **Museums** and turn it off. Wandbild remembers your choice.

The search covers the Met in New York, the Cleveland Museum of Art, and 55 other entries. Those are 54 museums in 20 countries plus all of Wikimedia Commons as one switchable source. Examples include the Belvedere, the Louvre, the Prado, the Rijksmuseum, and the Tate. Most of the European and other museum works come from Wikimedia Commons.

Wandbild offers only works whose record says public domain or CC0, with credit and licence kept with every work. Works under 3,840 pixels on the long side are marked "Under 4K" and can be hidden with the switch. For the museums from Wikimedia Commons and the Wikimedia Commons search itself, only JPEG pictures are offered and works under 1,600 pixels are left out. The Met does not give picture sizes, so its works are not marked. For the listed museums, works painted before 1850 are always offered, and a newer work is offered only when its artist is known and died more than 70 years ago. Wikimedia Commons can be turned off under **Museums**; its search has no reliable filter for explicit pictures, so explicit pictures may appear.

## Use pictures from other places

Some places offer free pictures, but their rules don't let a program collect them, for example Unsplash. **Find pictures elsewhere**, at the end of **Your own**, links to them. Download what you like, and then add it like your own pictures. Check there what the pictures may be used for.

## Take a picture off the wall

- **Do not show** keeps the picture but never hangs it.
- **Delete** removes it from Wandbild. The file on your phone stays.
