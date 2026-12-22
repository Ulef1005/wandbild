"""One large poster, small ones beside it, and the date."""
from wandbild.kit import layout


@layout("one-large", "One large", about="A large poster with five small ones and the date")
def one_large():
    return """
        a a b c d
        a a e f 0
    """
