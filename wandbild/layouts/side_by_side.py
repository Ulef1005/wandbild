"""Upright posters in a row, each of them whole."""
from wandbild.kit import layout


@layout("side-by-side", "Three side by side", about="Upright posters in a row, nothing cut off", whole=True)
def side_by_side():
    return "a b c"
