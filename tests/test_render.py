"""What is really painted on the wall."""
import pytest
from PIL import Image

from pictures import jpeg
from wandbild import kit, library, look, render


@pytest.mark.parametrize("mat, expected", [(0, (0, 0, 128)), (8, (242, 239, 232))])
def test_without_a_mat_the_picture_touches_its_frame(home, mat, expected):
    """#526: a mat of 0 on the picture wins over the house's and is what the display gets."""
    picture = library.change([library.add(jpeg("navy", (1600, 900)))["id"]], {"look": {"mat": mat}})[0]
    drawn = render.page("art", picture, look.resolve({"mat": 6, "frame": "black"}, {}, picture["look"]), [], kit.Home())
    with Image.open(render.jpeg(drawn)) as wall:
        row = [wall.getpixel((x, wall.height // 2)) for x in range(0, wall.width // 2, 4)]
    frame = max(x for x, colour in enumerate(row) if sum(colour) < 100 and colour[2] < 60)
    inside = row[frame + 3]
    assert all(abs(a - b) < 12 for a, b in zip(inside, expected, strict=True)), inside
