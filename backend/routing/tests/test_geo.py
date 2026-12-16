from django.test import SimpleTestCase

from routing.services import geo

DALLAS = (32.7767, -96.7970)
DENVER = (39.7392, -104.9903)


class GeoTests(SimpleTestCase):
    def test_haversine_dallas_denver(self):
        self.assertAlmostEqual(geo.haversine_mi(DALLAS, DENVER), 663, delta=3)

    def test_sample_miles_includes_start_every_interval_and_end(self):
        self.assertEqual(geo.sample_miles(55, 25), [0, 25, 50, 55])
        self.assertEqual(geo.sample_miles(50, 25), [0, 25, 50])

    def test_interpolate_along_midpoint(self):
        points = [(0.0, 0.0), (0.0, 1.0), (0.0, 2.0)]
        cum = [0, 10, 20]
        pt, seg, frac = geo.interpolate_along(points, cum, 15)
        self.assertEqual(seg, 1)
        self.assertAlmostEqual(frac, 0.5)
        self.assertAlmostEqual(pt[1], 1.5)

    def test_value_at_clamps_and_interpolates(self):
        self.assertEqual(geo.value_at([0, 10], [0, 100], -5), 0)
        self.assertEqual(geo.value_at([0, 10], [0, 100], 4), 40)
        self.assertEqual(geo.value_at([0, 10], [0, 100], 50), 100)

    def test_overlap(self):
        line = [(35.0, -100.0 + i * 0.05) for i in range(40)]
        far = [(36.0, -100.0 + i * 0.05) for i in range(40)]
        self.assertGreater(geo.overlap_fraction(line, line), 0.99)
        self.assertLess(geo.overlap_fraction(far, line), 0.01)

    def test_offset_point_moves_sideways(self):
        mid = (36.0, -100.9)
        left = geo.offset_point(DALLAS, DENVER, mid, 0.2)
        right = geo.offset_point(DALLAS, DENVER, mid, -0.2)
        # Equal distance on opposite sides of the trip line.
        self.assertAlmostEqual(geo.haversine_mi(mid, left), geo.haversine_mi(mid, right), delta=3)
        self.assertGreater(geo.haversine_mi(left, right), 200)

    def test_simplify_keeps_ends(self):
        pts = [(0, 0), (0, 0.5), (0, 1), (1, 1)]
        self.assertEqual(geo.simplify_indices(pts, 0.01), [0, 2, 3])
