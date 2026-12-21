from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.teePen import TeePen

import pytest

EXPECTED = [
    ("moveTo", ((0, 0),)),
    ("lineTo", ((0, 100),)),
    ("curveTo", ((50, 75), (60, 50), (50, 25))),
    ("qCurveTo", ((25, 0), (0, 0))),
    ("closePath", ()),
    ("moveTo", ((200, 0),)),
    ("lineTo", ((300, 0),)),
    ("endPath", ()),
    ("addComponent", ("a", (1, 0, 0, 1, 10, 20))),
]


def _draw(pen):
    pen.moveTo((0, 0))
    pen.lineTo((0, 100))
    pen.curveTo((50, 75), (60, 50), (50, 25))
    pen.qCurveTo((25, 0), (0, 0))
    pen.closePath()
    pen.moveTo((200, 0))
    pen.lineTo((300, 0))
    pen.endPath()
    pen.addComponent("a", (1, 0, 0, 1, 10, 20))


@pytest.mark.parametrize(
    "make_tee",
    [lambda pens: TeePen(*pens), lambda pens: TeePen(pens)],
    ids=["varargs", "iterable"],
)
def test_draws_to_every_pen(make_tee):
    pens = [RecordingPen(), RecordingPen(), RecordingPen()]
    _draw(make_tee(pens))

    for pen in pens:
        assert pen.value == EXPECTED
