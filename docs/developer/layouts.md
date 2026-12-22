---
audience: developer
verified: 0.7
---

# Add a layout for a collage

A layout says where the pictures of a collage hang. It's one file with one function that returns a map of the wall as text. People choose it in a moment under **Collage**, **Layout**.

```python
from wandbild.kit import layout


@layout("corner", "Corner", about="A large picture, four small ones, and the date")
def corner():
    return """
        a a b
        a a c
        d e 0
    """
```

Put the file into the `layouts` folder of the data folder, or into `wandbild/layouts/` for a pull request.

## Rules for a map

- Each letter is one picture. Repeat it to make the picture larger; its cells form a rectangle.
- `0` is the date. Leave it out if you don't want one.
- A map has 2 to 12 pictures and at most 24 lines and 24 columns. All lines are equally long.
- All cells have the same size, on a wall of 1920 by 1080.

## What Wandbild does

Wandbild chooses pictures that belong together and puts each into the field that suits its shape. At least 60 percent of a picture stays visible; otherwise the layout isn't used for these pictures.

With `whole=True`, the pictures hang in one row, each as whole as it hangs alone. Use it for upright pictures and a map of one line, such as `a b c`.
