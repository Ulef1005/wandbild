"""Four columns of pictures of different shapes, and the date."""
from wandbild.kit import layout


@layout("mixed", "Mixed grid", about="Seven pictures of different shapes and the date")
def mixed():
    return """
        0 b d f
        0 b d f
        0 b d f
        a b e f
        a b e f
        a c e g
        a c e g
        a c e g
    """
