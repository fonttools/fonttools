import math
import fontTools.misc.bezierTools as bezierTools
from fontTools.misc.bezierTools import (
    _is_linelike,
    calcQuadraticBounds,
    calcQuadraticArcLength,
    calcCubicBounds,
    calcCubicArcLength,
    closestPointsOnCubic,
    curveLineIntersections,
    curveCurveIntersections,
    lineLineIntersections,
    segmentPointAtT,
    splitLine,
    splitQuadratic,
    splitCubic,
    splitQuadraticAtT,
    splitCubicAtT,
    splitCubicAtTC,
    solveCubic,
)
import pytest


def test_calcQuadraticBounds():
    assert calcQuadraticBounds((0, 0), (50, 100), (100, 0)) == (0, 0, 100, 50.0)
    assert calcQuadraticBounds((0, 0), (100, 0), (100, 100)) == (0.0, 0.0, 100, 100)


def test_calcCubicBounds():
    assert calcCubicBounds((0, 0), (25, 100), (75, 100), (100, 0)) == (
        (0, 0, 100, 75.0)
    )
    assert calcCubicBounds((0, 0), (50, 0), (100, 50), (100, 100)) == (
        0.0,
        0.0,
        100,
        100,
    )
    assert calcCubicBounds((50, 0), (0, 100), (100, 100), (50, 0)) == pytest.approx(
        (35.566243, 0.000000, 64.433757, 75.000000)
    )


def test_splitLine():
    assert splitLine((0, 0), (100, 100), where=50, isHorizontal=True) == [
        ((0, 0), (50.0, 50.0)),
        ((50.0, 50.0), (100, 100)),
    ]
    assert splitLine((0, 0), (100, 100), where=100, isHorizontal=True) == [
        ((0, 0), (100, 100))
    ]
    assert splitLine((0, 0), (100, 100), where=0, isHorizontal=True) == [
        ((0, 0), (0, 0)),
        ((0, 0), (100, 100)),
    ]
    assert splitLine((0, 0), (100, 100), where=0, isHorizontal=False) == [
        ((0, 0), (0, 0)),
        ((0, 0), (100, 100)),
    ]
    assert splitLine((100, 0), (0, 0), where=50, isHorizontal=False) == [
        ((100, 0), (50, 0)),
        ((50, 0), (0, 0)),
    ]
    assert splitLine((0, 100), (0, 0), where=50, isHorizontal=True) == [
        ((0, 100), (0, 50)),
        ((0, 50), (0, 0)),
    ]
    assert splitLine((0, 100), (100, 100), where=50, isHorizontal=True) == [
        ((0, 100), (100, 100))
    ]


def assert_curves_approx_equal(actual_curves, expected_curves):
    assert len(actual_curves) == len(expected_curves)
    for acurve, ecurve in zip(actual_curves, expected_curves):
        assert len(acurve) == len(ecurve)
        for apt, ept in zip(acurve, ecurve):
            assert apt == pytest.approx(ept)


def test_splitQuadratic():
    assert splitQuadratic(
        (0, 0), (50, 100), (100, 0), where=150, isHorizontal=False
    ) == [((0, 0), (50, 100), (100, 0))]
    assert splitQuadratic(
        (0, 0), (50, 100), (100, 0), where=50, isHorizontal=False
    ) == [((0, 0), (25, 50), (50, 50)), ((50, 50), (75, 50), (100, 0))]
    assert splitQuadratic(
        (0, 0), (50, 100), (100, 0), where=25, isHorizontal=False
    ) == [((0, 0), (12.5, 25), (25, 37.5)), ((25, 37.5), (62.5, 75), (100, 0))]
    assert_curves_approx_equal(
        splitQuadratic((0, 0), (50, 100), (100, 0), where=25, isHorizontal=True),
        [
            ((0, 0), (7.32233, 14.64466), (14.64466, 25)),
            ((14.64466, 25), (50, 75), (85.3553, 25)),
            ((85.3553, 25), (92.6777, 14.64466), (100, -7.10543e-15)),
        ],
    )
    # XXX I'm not at all sure if the following behavior is desirable
    assert splitQuadratic((0, 0), (50, 100), (100, 0), where=50, isHorizontal=True) == [
        ((0, 0), (25, 50), (50, 50)),
        ((50, 50), (50, 50), (50, 50)),
        ((50, 50), (75, 50), (100, 0)),
    ]


def test_splitCubic():
    assert splitCubic(
        (0, 0), (25, 100), (75, 100), (100, 0), where=150, isHorizontal=False
    ) == [((0, 0), (25, 100), (75, 100), (100, 0))]
    assert splitCubic(
        (0, 0), (25, 100), (75, 100), (100, 0), where=50, isHorizontal=False
    ) == [
        ((0, 0), (12.5, 50), (31.25, 75), (50, 75)),
        ((50, 75), (68.75, 75), (87.5, 50), (100, 0)),
    ]
    assert_curves_approx_equal(
        splitCubic((0, 0), (25, 100), (75, 100), (100, 0), where=25, isHorizontal=True),
        [
            ((0, 0), (2.293792, 9.17517), (4.798045, 17.5085), (7.47414, 25)),
            ((7.47414, 25), (31.2886, 91.6667), (68.7114, 91.6667), (92.5259, 25)),
            ((92.5259, 25), (95.202, 17.5085), (97.7062, 9.17517), (100, 1.77636e-15)),
        ],
    )


def test_splitQuadraticAtT():
    assert splitQuadraticAtT((0, 0), (50, 100), (100, 0), 0.5) == [
        ((0, 0), (25, 50), (50, 50)),
        ((50, 50), (75, 50), (100, 0)),
    ]
    assert splitQuadraticAtT((0, 0), (50, 100), (100, 0), 0.5, 0.75) == [
        ((0, 0), (25, 50), (50, 50)),
        ((50, 50), (62.5, 50), (75, 37.5)),
        ((75, 37.5), (87.5, 25), (100, 0)),
    ]


def test_splitCubicAtT():
    assert splitCubicAtT((0, 0), (25, 100), (75, 100), (100, 0), 0.5) == [
        ((0, 0), (12.5, 50), (31.25, 75), (50, 75)),
        ((50, 75), (68.75, 75), (87.5, 50), (100, 0)),
    ]
    assert splitCubicAtT((0, 0), (25, 100), (75, 100), (100, 0), 0.5, 0.75) == [
        ((0, 0), (12.5, 50), (31.25, 75), (50, 75)),
        ((50, 75), (59.375, 75), (68.75, 68.75), (77.34375, 56.25)),
        ((77.34375, 56.25), (85.9375, 43.75), (93.75, 25), (100, 0)),
    ]


def test_splitCubicAtT_robustness():
    segment = ((-103, -231), (-61, -240), (-31.009, -245), (6, -245))
    _, tail = splitCubicAtT(*segment, 0.386637)
    assert tail[-1] == segment[-1]


def test_splitCubicAtTC_robustness():
    # Same curve and t as test_splitCubicAtT_robustness, as complex numbers:
    # without the fixup the tail ends at (5.999999999999993-245j).
    segment = (-103 - 231j, -61 - 240j, -31.009 - 245j, 6 - 245j)
    head, tail = splitCubicAtTC(*segment, 0.386637)
    assert head[0] == segment[0]
    assert tail[-1] == segment[-1]


def test_splitQuadraticAtT_robustness():
    # Without the fixup the tail ends at (-143.85999999999996, -158.18399999999994).
    segment = ((69.996, 92.927), (286.522, 231.449), (-143.86, -158.184))
    head, tail = splitQuadraticAtT(*segment, 0.14299)
    assert head[0] == segment[0]
    assert tail[-1] == segment[-1]


def test_splitQuadratic_robustness():
    # Without the fixup the tail ends at (-143.85999999999996, -158.18399999999994).
    segment = ((69.996, 92.927), (286.522, 231.449), (-143.86, -158.184))
    split = splitQuadratic(*segment, -120.0, False)
    assert len(split) == 2
    assert split[0][0] == segment[0]
    assert split[-1][-1] == segment[-1]


def test_splitCubic_robustness():
    # Without the fixup the tail ends at (5.999999999999993, -245.0).
    segment = ((-103, -231), (-61, -240), (-31.009, -245), (6, -245))
    split = splitCubic(*segment, -98.8, False)
    assert len(split) == 2
    assert split[0][0] == segment[0]
    assert split[-1][-1] == segment[-1]


def test_solveCubic():
    assert solveCubic(1, 1, -6, 0) == [-3.0, -0.0, 2.0]
    assert solveCubic(-10.0, -9.0, 48.0, -29.0) == [-2.9, 1.0, 1.0]
    assert solveCubic(-9.875, -9.0, 47.625, -28.75) == [-2.911392, 1.0, 1.0]
    assert solveCubic(1.0, -4.5, 6.75, -3.375) == [1.5, 1.5, 1.5]
    assert solveCubic(-12.0, 18.0, -9.0, 1.50023651123) == [0.5, 0.5, 0.5]
    assert solveCubic(9.0, 0.0, 0.0, -7.62939453125e-05) == [-0.0, -0.0, -0.0]


_segmentPointAtT_testData = [
    ([(0, 10), (200, 100)], 0.0, (0, 10)),
    ([(0, 10), (200, 100)], 0.5, (100, 55)),
    ([(0, 10), (200, 100)], 1.0, (200, 100)),
    ([(0, 10), (100, 100), (200, 50)], 0.0, (0, 10)),
    ([(0, 10), (100, 100), (200, 50)], 0.5, (100, 65.0)),
    ([(0, 10), (100, 100), (200, 50)], 1.0, (200, 50.0)),
    ([(0, 10), (100, 100), (200, 100), (300, 0)], 0.0, (0, 10)),
    ([(0, 10), (100, 100), (200, 100), (300, 0)], 0.5, (150, 76.25)),
    ([(0, 10), (100, 100), (200, 100), (300, 0)], 1.0, (300, 0)),
]


@pytest.mark.parametrize("segment, t, expectedPoint", _segmentPointAtT_testData)
def test_segmentPointAtT(segment, t, expectedPoint):
    point = segmentPointAtT(segment, t)
    assert expectedPoint == point


def test_closestPointsOnCubic_loop():
    # https://github.com/fonttools/fonttools/issues/3662
    # The other local minimum at t = 0.93492... is only 0.32 units farther.
    curve = ((40, 360), (380, 470), (30, -110), (218, 380))
    (hit,) = closestPointsOnCubic(*curve, (192, 296))
    assert hit.t == pytest.approx(0.352592586580872, abs=1e-14)
    assert hit.pt == pytest.approx((196.128063347176, 296.159319112271), abs=1e-12)


@pytest.mark.parametrize("scale", [1e-200, 1, 1e200])
def test_closestPointsOnCubic_three_minima(scale):
    # With u = 2t - 1, the unscaled squared distance is
    # 36 + 36*u**2 * (4*u**2 - 1)**2.
    curve = ((-6, 18), (30, -14), (-30, -14), (6, 18))
    scaled = [(x * scale, y * scale) for x, y in curve]
    hits = closestPointsOnCubic(*scaled, (0, 0))
    assert [p.t for p in hits] == pytest.approx([0.25, 0.5, 0.75], abs=1e-14)
    for hit, expected in zip(hits, [(6, 0), (0, -6), (-6, 0)]):
        assert tuple(v / scale for v in hit.pt) == pytest.approx(expected, abs=1e-12)


def test_closestPointsOnCubic_near_tie():
    # A degree-elevated parabola with two symmetric minima.
    curve = ((-6, 12), (-2, -4), (2, -4), (6, 12))
    hits = closestPointsOnCubic(*curve, (0, 6))
    dt = math.sqrt(3 / 8) / 2
    assert [p.t for p in hits] == pytest.approx([0.5 - dt, 0.5 + dt], abs=1e-14)

    (hit,) = closestPointsOnCubic(*curve, (1e-10, 6))
    assert hit.t == pytest.approx(0.806186217849286, abs=1e-14)


@pytest.mark.parametrize(
    "curve, target, times",
    [
        # Minimum on an S curve, close to the inflection point.
        (((0, 0), (0, 100), (100, -100), (100, 0)), (50, -10), [0.533282410661722]),
        # Both branches pass through the target at the crossing.
        (((36, -9), (-12, 13), (-12, -13), (36, 9)), (9, 0), [0.25, 0.75]),
        # The same point is reached at an endpoint and an interior cusp.
        (((0, 0), (1, 0), (-2, 0), (3, 0)), (0, 1), [0, 0.5]),
        # The large perpendicular distance must not turn local minima into ties.
        (((0, 0), (1, 0), (-2, 0), (3, 0)), (1, 1e30), [0.818985702054164]),
        # Both endpoints are closest.
        (((-1, 0), (-1, 4), (1, 4), (1, 0)), (0, -1), [0, 1]),
        # Stationary endpoints.
        (((0, 0), (0, 0), (0, 4), (0, 4)), (1, -2), [0]),
        (((0, 0), (0, 0), (0, 4), (0, 4)), (1, 6), [1]),
        # x(t) = (3t - 1)**3 gives a quintuple root of the derivative.
        (((-1, 0), (2, 0), (-4, 0), (8, 0)), (0, 1), [1 / 3]),
        (((2, 3),) * 4, (1, -5), [0]),
    ],
)
def test_closestPointsOnCubic(curve, target, times):
    hits = closestPointsOnCubic(*curve, target)
    assert [p.t for p in hits] == pytest.approx(times, abs=1e-14)


def test_intersections_straight_line():
    curve = ((548, 183), (548, 289), (450, 366), (315, 366))
    line1 = ((330, 376), (330, 286))
    pt = curveLineIntersections(curve, line1)[0][0]
    assert pt[0] == 330
    line = (pt, (330, 286))
    pt2 = (330.0001018806911, 295.5635754579425)
    assert bezierTools._line_t_of_pt(*line, pt2) > 0
    s = (19, 0)
    e = (110, 0)
    pt = (109.05194805194802, 0.0)
    assert bezierTools._line_t_of_pt(s, e, pt) == pytest.approx(0.98958184)


def test_collinear_vertical_lines_do_not_intersect():
    assert not lineLineIntersections((310, 0), (310, 10), (310, 800), (310, 810))


def test_calcQuadraticArcLength():
    # https://github.com/fonttools/fonttools/issues/3287
    assert calcQuadraticArcLength(
        (210, 333), (289, 333), (326.5, 290.5)
    ) == pytest.approx(127.9225)


@pytest.mark.parametrize(
    "segment, expectedLength",
    [
        (
            # https://github.com/fonttools/fonttools/issues/3502
            ((377, 469), (377, 468), (377, 472), (377, 472)),  # off by one unit
            3.32098765445,
        ),
        (
            # https://github.com/fonttools/fonttools/issues/3502
            ((242, 402), (242, 403), (242, 399), (242, 399)),  # off by one unit
            3.32098765445,
        ),
        (
            # https://github.com/fonttools/fonttools/issues/3514
            (
                (626.9918761593156, 1000.0),
                (639.133178223544, 1000.0),
                (650.1152019577394, 1000.0),
                (626.9918761593156, 1000.0),
            ),  # infinite recursion with Cython
            27.06159516422008,
        ),
    ],
)
def test_calcCubicArcLength(segment, expectedLength):
    assert calcCubicArcLength(*segment) == pytest.approx(expectedLength)


def test_intersections_linelike():
    seg1 = [(0.0, 0.0), (0.0, 0.25), (0.0, 0.75), (0.0, 1.0)]
    seg2 = [(0.0, 0.5), (0.25, 0.5), (0.75, 0.5), (1.0, 0.5)]
    pt = curveCurveIntersections(seg1, seg2)[0][0]
    assert pt == (0.0, 0.5)


# see https://github.com/fonttools/fonttools/issues/3962
def test_linelike_curve_curve_regression():
    seg1 = [(330, -1), (337, -1), (344, -1), (351, -1)]
    seg2 = [(342, -13), (341, 57), (381, 146), (472, 151)]
    assert _is_linelike(seg1)
    assert not _is_linelike(seg2)

    hits = curveCurveIntersections(seg1, seg2)
    assert len(hits) == 1
    hit = hits[0]
    pt1 = segmentPointAtT(seg1, hit.t1)
    pt2 = segmentPointAtT(seg2, hit.t2)

    dist = math.dist(pt1, pt2)
    # sanity check that the two points are approximately equal
    # (before the fix, the dist was ~100)
    assert abs(dist) < 0.001
