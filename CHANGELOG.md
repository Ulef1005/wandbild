# Changelog

## 0.10.0, 23 December 2026

The first release. Not tried on the real thing yet: connecting a Samsung Frame to Wandbild in a container, the brightness and colour tone on a TV, the integration in a running Home Assistant, and the services that suggest tags. The backup file is not encrypted; the guide shows how to encrypt it. The search for TVs often finds nothing from a container; type the address there.

- **Search 29 museums at once.** 27 museums in Europe are new, among them the Belvedere, the Louvre, the Prado and the Rijksmuseum. Tap several works and add them together, turn museums on and off, and load more results.
- **Setup finds your TV.** When you add a Samsung Frame, Wandbild lists the TVs that answer in your home network. You can still type the address.
- **Links to free pictures elsewhere,** such as Unsplash, whose rules don't let a program collect them.
- **Suggested tags.** A model on your own computer or Claude looks at your pictures and suggests tags. It is off until you connect a service, you accept each tag, private pictures stay at home, and it stops at a monthly limit.
- **Home Assistant.** An integration shows each display with its picture, its state, and the reason, and has buttons for another picture, back to the plan, and go dark.
- **Darker and warmer in the evening.** A moment can set the brightness and the colour tone of a Samsung Frame, and a light sensor from Home Assistant can decide on the brightness instead. Afterwards the TV gets its own values back.
- **Backup and restore in the app.** Setup, Your home saves your pictures, settings and keys as one file, and puts them back on this computer or a new one.
- **Install with Docker.** One image for PCs and for a Raspberry Pi.
- **New tutorials and guides,** and a [short summary for AI assistants](https://ulef1005.github.io/wandbild/llms.txt).
- **A TV that misses the command to go dark is asked again,** three times at most, so it no longer stays on all night.
- **All code was reviewed as a whole.** The first password can no longer be set from outside through two proxies, errors no longer show a TV's token, and a display that Wandbild put to sleep wakes again even if the app was stopped at that moment.
- **Long photo albums keep their photos.** In an album with more than 1,000 photos, a new one no longer pushes an old one and its tags out of Wandbild.
- **Four of the 30 paintings are new.** They replace pictures by artists who died less than 70 years ago, which may still be protected in Europe.

## 0.9.0, 22 December 2026

- **Art stays quick with thousands of pictures.** Only the pictures near the visible part are built, and a change no longer loads the whole collection again. Choosing a picture for a display works the same way.
- **Sort your pictures** by age, title, artist, when they were shown, or colour.

## 0.8.1, 22 December 2026

- **The selected tab is easy to see.** It has the same colour as a selected tag: brass in dark mode, deep green in light mode.

## 0.8.0, 22 December 2026

- **One tag makes a collage.** All its pictures share the occasion's tag, or one of the tags you chose for the moment. Today and This week name the tag. The same style is preferred, no longer required.

## 0.7.2, 22 December 2026

- **A collage gives up less easily.** When too few pictures fit both the moment and an occasion such as Christmas, it now takes all pictures of the occasion.
- **Custom rules for art alone count when a collage finds no company.** Before, an upright picture could hang alone although a rule allowed only wide ones.

## 0.7.1, 22 December 2026

- **This week stays up to date.** An open page follows a changed plan and the picture that hangs, within 15 seconds.
- **This week shows collages.** Before, it showed only the first picture of a collage.

## 0.7.0, 22 December 2026

- **Collages.** A moment can hang several pictures at once, so upright posters fill a wide screen. The pictures share a subject, such as cats or the sea, and a style. Open a moment under Day and choose **Collage**. (#541)
- **A new kind of add-on.** A layout for a collage is one Python file with a small map of the wall.

## 0.6.0, 22 December 2026

- **A new picture every so often.** Open a moment under Day, select **More**, and enter how many minutes each picture stays.

## 0.5.0, 22 December 2026

- **Photo albums from Immich.** Connect your Immich server under Setup, Photo albums, and choose the albums to show. New photos follow within the hour, and a photo that leaves its album leaves the wall. Wandbild only reads from Immich. (#29)
- **A new kind of add-on.** Another photo service with albums is one Python file.

## 0.4.1, 22 December 2026

- **Cut off the edges of a scan.** An old print often has a border of blank paper. Open the picture, then **How it hangs**, and choose how much to cut off. The original stays as it is.

## 0.4.0, 22 December 2026

- **Main tags and background tags.** A picture of a pool with mountains far behind it no longer comes up when you ask for mountains and have pictures of them. Open a picture and tap the tag under **Only in the background**.

## 0.3.2, 22 December 2026

- **A tag for adult pictures.** Adult is now one of the tags that come with Wandbild. A custom rule that never uses pictures tagged Adult keeps them off the wall.

## 0.3.1, 22 December 2026

- **The Frame stays on after quick changes too.** When two pictures followed each other within a minute, the TV went dark and Wandbild took it for switched off by hand. (#539)

## 0.3.0, 22 December 2026

- **Custom rules.** Say which pictures may hang, for example only wide ones when art hangs alone. You find them under Day, Rules. A new kind of rule is one Python file.

## 0.2.1, 22 December 2026

- **The Frame stays on.** A Samsung Frame goes dark by itself about a minute after a new picture. Wandbild now switches it back on, instead of taking it for switched off by hand. (#539)

## 0.2.0, 22 December 2026

Wandbild is rebuilt from the ground up, and much simpler to use. Data from the development version before it is not carried over.

- **Four places.** Today, Day, Art and Setup replace the earlier admin pages. (#532)
- **A plan in plain words.** Two kinds of day, a few moments each, and rules that read as sentences and can be reset. (#532)
- **Your own pictures.** Add many at once, describe them together, and keep them private by default. Titles, dates and keywords come from the file; the place is thrown away.
- **Why it hangs there.** Every picture on Today and in the week ahead names its reason.
- **It leaves the display alone.** A display that is in use or was switched off by hand is never touched.
- **Plug-ins, displays and museums are one file each,** found without a restart and tried out in the app.
- **Thirty paintings from the start,** CC0 from The Cleveland Museum of Art, and a search in two museums.
- **A frame without a mat.** Mat None hangs the picture right in its frame. (#526)
- A new logo, a new website and new docs.

## Before 0.2.0

The first version was never released. Its changes are in [the changelog of that time](https://github.com/Ulef1005/wandbild/blob/079f656/CHANGELOG.md).
