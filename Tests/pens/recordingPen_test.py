from fontTools.pens.recordingPen import (
    RecordingPen,
    DecomposingRecordingPen,
    RecordingPointPen,
    lerpRecordings,
)
import pytest


class _TestGlyph(object):
    def draw(self, pen):
        pen.moveTo((0.0, 0.0))
        pen.lineTo((0.0, 100.0))
        pen.curveTo((50.0, 75.0), (60.0, 50.0), (50.0, 0.0))
        pen.closePath()

    def drawPoints(self, pen):
        pen.beginPath(identifier="abc")
        pen.addPoint((0.0, 0.0), "line", False, "start", identifier="0000")
        pen.addPoint((0.0, 100.0), "line", False, None, identifier="0001")
        pen.addPoint((50.0, 75.0), None, False, None, identifier="0002")
        pen.addPoint((60.0, 50.0), None, False, None, identifier="0003")
        pen.addPoint((50.0, 0.0), "curve", True, "last", identifier="0004")
        pen.endPath()


class RecordingPenTest(object):
    def test_addComponent(self):
        pen = RecordingPen()
        pen.addComponent("a", (2, 0, 0, 3, -10, 5))
        assert pen.value == [("addComponent", ("a", (2, 0, 0, 3, -10, 5)))]

    def test_replay_var_component_kwargs(self):
        pen = RecordingPen()
        pen.addVarComponent("a", None, {"wght": 0.5}, resetUnspecifiedAxes=True)

        replayed = RecordingPen()
        pen.replay(replayed)

        assert replayed.value == pen.value


class DecomposingRecordingPenTest(object):
    def test_addComponent_decomposed(self):
        pen = DecomposingRecordingPen({"a": _TestGlyph()})
        pen.addComponent("a", (2, 0, 0, 3, -10, 5))
        assert pen.value == [
            ("moveTo", ((-10.0, 5.0),)),
            ("lineTo", ((-10.0, 305.0),)),
            ("curveTo", ((90.0, 230.0), (110.0, 155.0), (90.0, 5.0))),
            ("closePath", ()),
        ]

    def test_addComponent_missing_raises(self):
        pen = DecomposingRecordingPen(dict())
        with pytest.raises(KeyError) as excinfo:
            pen.addComponent("a", (1, 0, 0, 1, 0, 0))
        assert excinfo.value.args[0] == "a"


class RecordingPointPenTest:
    def test_record_and_replay(self):
        pen = RecordingPointPen()
        glyph = _TestGlyph()
        glyph.drawPoints(pen)
        pen.addComponent("a", (2, 0, 0, 2, -10, 5))

        assert pen.value == [
            ("beginPath", (), {"identifier": "abc"}),
            ("addPoint", ((0.0, 0.0), "line", False, "start"), {"identifier": "0000"}),
            ("addPoint", ((0.0, 100.0), "line", False, None), {"identifier": "0001"}),
            ("addPoint", ((50.0, 75.0), None, False, None), {"identifier": "0002"}),
            ("addPoint", ((60.0, 50.0), None, False, None), {"identifier": "0003"}),
            ("addPoint", ((50.0, 0.0), "curve", True, "last"), {"identifier": "0004"}),
            ("endPath", (), {}),
            ("addComponent", ("a", (2, 0, 0, 2, -10, 5)), {}),
        ]

        pen2 = RecordingPointPen()
        pen.replay(pen2)

        assert pen2.value == pen.value


class LerpRecordingsTest:
    @pytest.mark.parametrize(
        "factor, expected",
        [
            (0, [(0, 0), (0, 100), None]),
            (0.5, [(5, 0), (0, 105), None]),
            (1, [(10, 0), (0, 110), None]),
        ],
    )
    def test_offcurve_only_contour(self, factor, expected):
        first = [("qCurveTo", ((0, 0), (0, 100), None)), ("closePath", ())]
        second = [("qCurveTo", ((10, 0), (0, 110), None)), ("closePath", ())]
        assert list(lerpRecordings(first, second, factor)) == [
            ("qCurveTo", expected),
            ("closePath", []),
        ]

    @pytest.mark.parametrize("last", [((100, 0),), (), ((100, 0), None)])
    def test_mismatched_sentinel(self, last):
        points = ((0, 0), (0, 100))
        first = [("qCurveTo", (*points, None))]
        second = [("qCurveTo", (*points, *last))]
        for recordings in ((first, second), (second, first)):
            with pytest.raises(ValueError, match="Mismatched qCurveTo operands"):
                list(lerpRecordings(*recordings))

    def test_oncurve_contour(self):
        start = ("moveTo", [(0, 0)])
        close = ("closePath", [])
        first = [start, ("qCurveTo", iter([(0, 100), (100, 0)])), close]
        second = [start, ("qCurveTo", [(0, 110), (90, 0)]), close]
        expected = ("qCurveTo", [(0, 105), (95, 0)])
        assert list(lerpRecordings(first, second)) == [start, expected, close]

    @pytest.mark.parametrize("op", ["qCurveTo", "curveTo"])
    def test_mismatched_point_counts(self, op):
        points = ((0, 10), (10, 10), (10, 0))
        first = [(op, points)]
        second = [(op, (*points, (20, 0)))]
        for recordings in ((first, second), (second, first)):
            with pytest.raises(ValueError):
                list(lerpRecordings(*recordings))
