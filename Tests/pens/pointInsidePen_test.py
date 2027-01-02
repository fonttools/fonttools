from io import StringIO
from fontTools.pens.pointInsidePen import PointInsidePen
import unittest


class PointInsidePenTest(unittest.TestCase):
    def test_line(self):
        def draw_triangles(pen):
            pen.moveTo((0, 0))
            pen.lineTo((10, 5))
            pen.lineTo((10, 0))
            pen.moveTo((9, 1))
            pen.lineTo((4, 1))
            pen.lineTo((9, 4))
            pen.closePath()

        self.assertEqual(
            " *********" "   **    *" "     **  *" "       * *" "         *",
            self.render(draw_triangles, even_odd=True),
        )

        self.assertEqual(
            " *********" "   *******" "     *****" "       ***" "         *",
            self.render(draw_triangles, even_odd=False),
        )

    def test_curve(self):
        def draw_curves(pen):
            pen.moveTo((0, 0))
            pen.curveTo((9, 1), (9, 4), (0, 5))
            pen.moveTo((10, 5))
            pen.curveTo((1, 4), (1, 1), (10, 0))
            pen.closePath()

        self.assertEqual(
            "***    ***" "****  ****" "***    ***" "****  ****" "***    ***",
            self.render(draw_curves, even_odd=True),
        )

        self.assertEqual(
            "***    ***" "**********" "**********" "**********" "***    ***",
            self.render(draw_curves, even_odd=False),
        )

    def test_cubic_tangent_and_crossing(self):
        # x(t) = 3t, y(t) = (3t - 1)**2 * (2 - 3t). The curve touches
        # y = 0 at x = 1, then crosses it at x = 2.
        for even_odd in (False, True):
            for x, inside in [(-1, False), (0.5, True), (1.5, True), (2.5, False)]:
                with self.subTest(x=x, even_odd=even_odd):
                    pen = PointInsidePen(None, (x, 0), even_odd)
                    pen.moveTo((0, 2))
                    pen.curveTo((1, -3), (2, 4), (3, -4))
                    pen.lineTo((0, -4))
                    pen.closePath()
                    self.assertEqual(pen.getResult(), inside)
                    if not even_odd:
                        self.assertEqual(pen.getWinding(), -1 if inside else 0)

    def test_cubic_tangent_near_crossing(self):
        # x(t) = 48t, y(t) = 3(2t - 1)**2 * (16t - 9). The ray touches
        # at x = 24 and crosses at x = 27. solveCubic merges them at x = 25.
        for even_odd in (False, True):
            for x, inside in [(23, True), (26, True), (28, False)]:
                with self.subTest(x=x, even_odd=even_odd):
                    pen = PointInsidePen(None, (x, 0), even_odd)
                    pen.moveTo((0, -27))
                    pen.curveTo((16, 25), (32, -23), (48, 21))
                    pen.lineTo((0, 21))
                    pen.closePath()
                    self.assertEqual(pen.getResult(), inside)

    def test_cubic_tangent_near_endpoint(self):
        # y(t) = 3(19t - 18)**2 * (t - 1). The crossing at the end
        # can round to just beyond t = 1 when recovered from the tangent.
        pen = PointInsidePen(None, (56, 0))
        pen.moveTo((0, -972))
        pen.curveTo((19, 36), (38, -1), (57, 0))
        pen.lineTo((57, 2))
        pen.lineTo((0, 2))
        pen.closePath()
        self.assertEqual(pen.getWinding(), 1)

    def test_cubic_crossing_outside_segment(self):
        # y(t) = 3(t - 1 + e)**2 * (t - 1 - e/2). The tangent is
        # behind the ray's origin and the crossing is beyond t = 1.
        e = 2**-18
        pen = PointInsidePen(None, (3 - 1.5 * e, 0))
        pen.moveTo((0, -3 * (1 - e) ** 2 * (1 + e / 2)))
        pen.curveTo((1, 1.5 * e * (1 - e**2)), (2, -1.5 * e**3), (3, -1.5 * e**3))
        pen.closePath()
        self.assertEqual(pen.getWinding(), 0)

    def test_cubic_stationary_crossing(self):
        # y(t) = (2t - 1)**3 crosses the ray despite a horizontal tangent.
        pen = PointInsidePen(None, (1, 0))
        pen.moveTo((0, -1))
        pen.curveTo((1, 1), (2, -1), (3, 1))
        pen.lineTo((0, 1))
        pen.closePath()
        self.assertEqual(pen.getWinding(), 1)

    def test_cubic_crossing_behind_ray(self):
        # The crossings at x = 6 and x = 9 cancel. The one at x = 3
        # changes the side of the curve but is behind the ray's origin.
        pen = PointInsidePen(None, (4, 0))
        pen.moveTo((0, -18))
        pen.curveTo((4, 26), (8, -26), (12, 18))
        pen.lineTo((0, 18))
        pen.closePath()
        self.assertEqual(pen.getWinding(), 0)

    def test_qCurve_endpoint_on_ray(self):
        # Degree elevation leaves a tiny cubic term, so solveCubic returns the
        # root at the end of this curve as 1.0000000000000002.
        for even_odd in (False, True):
            pen = PointInsidePen(None, (-3.5, 2), even_odd)
            pen.moveTo((-3, 5))
            pen.qCurveTo((-5, -2), (-3, 2))
            pen.closePath()
            self.assertTrue(pen.getResult())

    def test_qCurve(self):
        def draw_qCurves(pen):
            pen.moveTo((0, 0))
            pen.qCurveTo((15, 2), (0, 5))
            pen.moveTo((10, 5))
            pen.qCurveTo((-5, 3), (10, 0))
            pen.closePath()

        self.assertEqual(
            "***     **" "****   ***" "***    ***" "***   ****" "**     ***",
            self.render(draw_qCurves, even_odd=True),
        )

        self.assertEqual(
            "***     **" "**********" "**********" "**********" "**     ***",
            self.render(draw_qCurves, even_odd=False),
        )

    @staticmethod
    def render(draw_function, even_odd):
        result = StringIO()
        for y in range(5):
            for x in range(10):
                pen = PointInsidePen(None, (x + 0.5, y + 0.5), even_odd)
                draw_function(pen)
                if pen.getResult():
                    result.write("*")
                else:
                    result.write(" ")
        return result.getvalue()

    def test_contour_no_solutions(self):
        def draw_contour(pen):
            pen.moveTo((969, 230))
            pen.curveTo((825, 348), (715, 184), (614, 202))
            pen.lineTo((614, 160))
            pen.lineTo((969, 160))
            pen.closePath()

        piPen = PointInsidePen(None, (750, 295))  # this point is outside
        draw_contour(piPen)
        self.assertEqual(piPen.getWinding(), 0)
        self.assertEqual(piPen.getResult(), False)

        piPen = PointInsidePen(None, (835, 190))  # this point is inside
        draw_contour(piPen)
        self.assertEqual(piPen.getWinding(), 1)
        self.assertEqual(piPen.getResult(), True)

    def test_contour_square_closed(self):
        def draw_contour(pen):
            pen.moveTo((100, 100))
            pen.lineTo((-100, 100))
            pen.lineTo((-100, -100))
            pen.lineTo((100, -100))
            pen.closePath()

        piPen = PointInsidePen(None, (0, 0))  # this point is inside
        draw_contour(piPen)
        self.assertEqual(piPen.getWinding(), 1)
        self.assertEqual(piPen.getResult(), True)

    def test_contour_square_opened(self):
        def draw_contour(pen):
            pen.moveTo((100, 100))
            pen.lineTo((-100, 100))
            pen.lineTo((-100, -100))
            pen.lineTo((100, -100))
            # contour not explicitly closed

        piPen = PointInsidePen(None, (0, 0))  # this point is inside
        draw_contour(piPen)
        self.assertEqual(piPen.getWinding(), 1)
        self.assertEqual(piPen.getResult(), True)

    def test_contour_circle(self):
        def draw_contour(pen):
            pen.moveTo((0, 100))
            pen.curveTo((-55, 100), (-100, 55), (-100, 0))
            pen.curveTo((-100, -55), (-55, -100), (0, -100))
            pen.curveTo((55, -100), (100, -55), (100, 0))
            pen.curveTo((100, 55), (55, 100), (0, 100))

        piPen = PointInsidePen(None, (50, 50))  # this point is inside
        draw_contour(piPen)
        self.assertEqual(piPen.getResult(), True)

        piPen = PointInsidePen(None, (50, -50))  # this point is inside
        draw_contour(piPen)
        self.assertEqual(piPen.getResult(), True)

    def test_contour_diamond(self):
        def draw_contour(pen):
            pen.moveTo((0, 100))
            pen.lineTo((100, 0))
            pen.lineTo((0, -100))
            pen.lineTo((-100, 0))
            pen.closePath()

        piPen = PointInsidePen(None, (-200, 0))  # this point is outside
        draw_contour(piPen)
        self.assertEqual(piPen.getWinding(), 0)

        piPen = PointInsidePen(None, (-200, 100))  # this point is outside
        draw_contour(piPen)
        self.assertEqual(piPen.getWinding(), 0)

        piPen = PointInsidePen(None, (-200, -100))  # this point is outside
        draw_contour(piPen)
        self.assertEqual(piPen.getWinding(), 0)

        piPen = PointInsidePen(None, (-200, 50))  # this point is outside
        draw_contour(piPen)
        self.assertEqual(piPen.getWinding(), 0)

    def test_contour_integers(self):
        def draw_contour(pen):
            pen.moveTo((728, 697))
            pen.lineTo((504, 699))
            pen.curveTo((487, 719), (508, 783), (556, 783))
            pen.lineTo((718, 783))
            pen.curveTo((739, 783), (749, 712), (728, 697))
            pen.closePath()

        piPen = PointInsidePen(None, (416, 783))  # this point is outside
        draw_contour(piPen)
        self.assertEqual(piPen.getWinding(), 0)

    def test_contour_decimals(self):
        def draw_contour(pen):
            pen.moveTo((727.546875, 697.0))
            pen.lineTo((504.375, 698.515625))
            pen.curveTo(
                (487.328125, 719.359375),
                (507.84375, 783.140625),
                (555.796875, 783.140625),
            )
            pen.lineTo((717.96875, 783.140625))
            pen.curveTo(
                (738.890625, 783.140625), (748.796875, 711.5), (727.546875, 697.0)
            )
            pen.closePath()

        piPen = PointInsidePen(None, (416.625, 783.140625))  # this point is outside
        draw_contour(piPen)
        self.assertEqual(piPen.getWinding(), 0)

    def test_contour2_integers(self):
        def draw_contour(pen):
            pen.moveTo((51, 22))
            pen.lineTo((51, 74))
            pen.lineTo((83, 50))
            pen.curveTo((83, 49), (82, 48), (82, 47))
            pen.closePath()

        piPen = PointInsidePen(None, (21, 50))  # this point is outside
        draw_contour(piPen)
        self.assertEqual(piPen.getWinding(), 0)

    def test_contour2_decimals(self):
        def draw_contour(pen):
            pen.moveTo((51.25, 21.859375))
            pen.lineTo((51.25, 73.828125))
            pen.lineTo((82.5, 50.0))
            pen.curveTo((82.5, 49.09375), (82.265625, 48.265625), (82.234375, 47.375))
            pen.closePath()

        piPen = PointInsidePen(None, (21.25, 50.0))  # this point is outside
        draw_contour(piPen)
        self.assertEqual(piPen.getWinding(), 0)


if __name__ == "__main__":
    import sys

    sys.exit(unittest.main())
