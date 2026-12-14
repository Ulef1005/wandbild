# Components

One folder per approved component with `preview.html`, `light.png` and `dark.png`. `components.css` is shared by all of them. `../sources/components/build.cjs` writes the folders. Each approval is quoted in the pull request that brought the component in; the rules are in [../BRAND.md](../BRAND.md) § 6.

| Id | Component | States |
| --- | --- | --- |
| CO01 | [Page header](CO01-PageHeader/preview.html) | default |
| CO02 | [Range switch](CO02-RangeSwitch/preview.html) | 3 h, 12 h, 24 h, focus |
| CO03 | [Open room](CO03-OpenRoom/preview.html) | showing now, Art Mode, TV off |
| CO04 | [Closed room](CO04-ClosedRoom/preview.html) | default, focus, loading, picture missing, TV off, Art Mode |
| CO05 | [TV frame](CO05-TvFrame/preview.html) | picture, loading, picture missing |
| CO06 | [Mount](CO06-Mount/preview.html) | picture, loading, picture missing |
| CO07 | [Tag](CO07-Tag/preview.html) | default |
| CO08 | [Buttons](CO08-Buttons/preview.html) | filled, second choice, delete, not available, focus |
| CO09 | [Notice](CO09-Notice/preview.html) | error, empty |
| CO10 | [Time to leave (TV)](CO10-TimeToLeave/preview.html) | default |
| CO11 | [Child card (TV)](CO11-ChildCard/preview.html) | first child, second child |
| CO12 | [Picture with label (TV)](CO12-PictureWithLabel/preview.html) | default |
| CO13 | [Week calendar (TV)](CO13-WeekCalendar/preview.html) | default, with a free day |
| CO14 | [Joke of the day (TV)](CO14-Joke/preview.html) | short, long |
| CO15 | [Weather, 3 days (TV)](CO15-Weather/preview.html) | default, picture missing |
| CO16 | [Mountain weather (TV)](CO16-MountainWeather/preview.html) | default |
| CO17 | [Snow (TV)](CO17-Snow/preview.html) | default |
| CO18 | [Timetable (TV)](CO18-Timetable/preview.html) | changed and cancelled lesson, second child, numbers instead of times |
| CO19 | [Monstera (TV)](CO19-Monstera/preview.html) | fine, thirsty |
| CO20 | [Mini (TV)](CO20-Mini/preview.html) | not charging, charging |
| CO21 | [Block states (TV)](CO21-BlockStates/preview.html) | too much (a full timetable with long subjects cut by "…"), old data, no data |
| CO22 | [Tomorrow (TV)](CO22-Tomorrow/preview.html) | five entries, two entries, too much, nothing on |
| CO23 | [Birthday (TV)](CO23-Birthday/preview.html) | one, two, picture missing |
| CO24 | [Bin (TV)](CO24-Bin/preview.html) | one, two, picture missing |
| CO25 | [TV status](CO25-TvStatus/preview.html) | Wandbild screen, Art Mode, off, normal TV, something else, not as planned, no answer; remote buttons greyed out |
| CO26 | [Today (TV)](CO26-Today/preview.html) | two entries, too much, nothing on, old weather |
| CO27 | [Picture (TV)](CO27-Picture/preview.html) | landscape, portrait with its border trimmed, picture missing |
| CO28 | [Menu (app)](CO28-Menu/preview.html) | the five sections, the logo, the account, a section's pages; the phone layout is in AD01 to AD22; Setup adds API access, hidden for Family |
| CO29 | [Tag pill (app)](CO29-TagPill/preview.html) | on a card (main filled, other outlined), as a filter (chosen, Few), with its remove button, Add a tag |
| CO30 | [Icons (app)](CO30-Icons/preview.html) | remove, add, done, drag, edit, open; alone and before a word |

CO28 to CO30 are the admin app's. They also need `admin.css`, loaded after `components.css`; `../sources/admin/build.cjs` holds their markup, and `../sources/components/build.cjs` writes their previews.

CO13 to CO24, CO26 and CO27 are blocks. They also need `blocks.css`, loaded after `components.css`, and `../sources/blocks/build.cjs` writes them.
