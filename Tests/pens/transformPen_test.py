from fontTools.misc.transform import Transform
from fontTools.pens.recordingPen import RecordingPen
from fontTools.pens.transformPen import TransformPen

import pytest


def _draw(pen):
    pen.moveTo((0, 0))
    pen.lineTo((0, 100))
    pen.curveTo((50, 75), (60, 50), (50, 25), (0, 0))
    pen.closePath()


@pytest.mark.parametrize(
    "transformation",
    [(2, 0, 0.5, 2, -10, 0), Transform(2, 0, 0.5, 2, -10, 0)],
    ids=["tuple", "Transform"],
)
def test_transform_segments(transformation):
    rec = RecordingPen()
    _draw(TransformPen(rec, transformation))

    # x' = 2 * x + 0.5 * y - 10, y' = 2 * y
    assert rec.value == [
        ("moveTo", ((-10, 0),)),
        ("lineTo", ((40, 200),)),
        ("curveTo", ((127.5, 150), (135, 100), (102.5, 50), (-10, 0))),
        ("closePath", ()),
    ]


def test_qCurveTo():
    rec = RecordingPen()
    pen = TransformPen(rec, (1, 0, 0, 1, 10, 20))
    pen.moveTo((0, 0))
    pen.qCurveTo((0, 100), (100, 100))
    pen.endPath()

    assert rec.value == [
        ("moveTo", ((10, 20),)),
        ("qCurveTo", ((10, 120), (110, 120))),
        ("endPath", ()),
    ]


def test_qCurveTo_no_on_curve_point():
    rec = RecordingPen()
    pen = TransformPen(rec, (2, 0, 0, 2, 0, 0))
    pen.qCurveTo((0, 0), (0, 100), (100, 100), (100, 0), None)
    pen.closePath()

    assert rec.value == [
        ("qCurveTo", ((0, 0), (0, 200), (200, 200), (200, 0), None)),
        ("closePath", ()),
    ]


def test_addComponent():
    rec = RecordingPen()
    pen = TransformPen(rec, (2, 0, 0, 2, -10, 5))
    pen.addComponent("a", (1, 0, 0, 1, -10, 5))

    assert rec.value == [("addComponent", ("a", Transform(2, 0, 0, 2, -30, 15)))]
