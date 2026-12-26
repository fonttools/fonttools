from itertools import permutations

import pytest

from fontTools.pens.statisticsPen import StatisticsControlPen, StatisticsPen


def draw_squares(pen, origins, close_explicitly=False):
    for x, y in origins:
        pen.moveTo((x, y))
        pen.lineTo((x + 10, y))
        pen.lineTo((x + 10, y + 10))
        pen.lineTo((x, y + 10))
        if close_explicitly:
            pen.lineTo((x, y))
        pen.closePath()


@pytest.mark.parametrize("PenClass", [StatisticsPen, StatisticsControlPen])
@pytest.mark.parametrize("close_explicitly", [False, True])
@pytest.mark.parametrize("origins", list(permutations([(0, 0), (100, 0), (0, 100)])))
def test_area_does_not_depend_on_contour_order(PenClass, close_explicitly, origins):
    pen = PenClass()
    draw_squares(pen, origins, close_explicitly)
    assert pen.area == pytest.approx(300)


def test_control_pen_single_contour():
    pen = StatisticsControlPen()
    draw_squares(pen, [(5, 5)])
    assert pen.area == pytest.approx(100)
