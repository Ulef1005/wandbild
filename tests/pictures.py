"""Small pictures made for a test, with whatever a camera or a photo program would have written into them."""
import io

from PIL import Image


def no_nights():
    """For a test that looks at the real clock: it must also pass late in the evening."""
    from wandbild import plan
    for moment in plan.moments():
        if moment["show"] == "rest":
            plan.remove_moment(moment["id"])


def jpeg(colour="navy", size=(600, 400), taken=None, title=None, gps=False, rotate=None, windows_words=None) -> bytes:
    exif = Image.Exif()
    if title:
        exif[0x010E] = title
    if rotate:
        exif[0x0112] = rotate
    if windows_words:
        exif[0x9C9E] = windows_words.encode("utf-16-le")
    if taken:
        exif.get_ifd(0x8769)[0x9003] = taken
    if gps:
        exif.get_ifd(0x8825)[1] = "N"
        exif.get_ifd(0x8825)[2] = (48.0, 18.0, 0.0)
    out = io.BytesIO()
    Image.new("RGB", size, colour).save(out, "JPEG", exif=exif)
    return out.getvalue()


def png(colour=(255, 0, 0, 0), size=(300, 300)) -> bytes:
    out = io.BytesIO()
    Image.new("RGBA", size, colour).save(out, "PNG")
    return out.getvalue()
