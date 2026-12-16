import random

from django.test import SimpleTestCase

from routing.services.risk import Risk, assess, classify_rain, classify_snow, classify_wind

L, M, H, S, N = Risk.LOW, Risk.MODERATE, Risk.HIGH, Risk.SEVERE, Risk.NO_TRAVEL


class ThresholdTests(SimpleTestCase):
    def test_wind_bands(self):
        cases = [(0, L), (24.9, L), (25, M), (34.9, M), (35, H), (44.9, H), (45, S), (54.9, S), (55, N), (80, N)]
        for mph, expected in cases:
            with self.subTest(mph=mph):
                self.assertEqual(classify_wind(mph), expected)

    def test_rain_bands(self):
        cases = [(0, L), (0.09, L), (0.10, M), (0.24, M), (0.25, H), (0.49, H), (0.50, S), (1.00, S), (1.01, N)]
        for rate, expected in cases:
            with self.subTest(rate=rate):
                self.assertEqual(classify_rain(rate), expected)

    def test_snow_bands(self):
        cases = [(0, L), (0.49, L), (0.5, M), (0.99, M), (1.0, H), (1.99, H), (2.0, S), (3.0, S), (3.01, N)]
        for rate, expected in cases:
            with self.subTest(rate=rate):
                self.assertEqual(classify_snow(rate), expected)


class LoadRuleTests(SimpleTestCase):
    def test_55_mph_is_no_travel_for_any_load(self):
        self.assertEqual(assess(55, 0, 0, 0).level, N)

    def test_45_to_54_mph_over_30000_lb_is_no_travel(self):
        self.assertEqual(assess(45, 0, 0, 30_001).level, N)
        self.assertEqual(assess(54.9, 0, 0, 30_001).level, N)
        self.assertEqual(assess(50, 0, 0, 30_000).level, S)  # exactly 30,000 is not "over"

    def test_35_to_44_mph_over_40000_lb_is_severe(self):
        self.assertEqual(assess(35, 0, 0, 40_001).level, S)
        self.assertEqual(assess(44.9, 0, 0, 40_001).level, S)
        self.assertEqual(assess(40, 0, 0, 40_000).level, H)

    def test_load_rules_do_not_touch_light_wind(self):
        self.assertEqual(assess(34, 0, 0, 80_000).level, M)

    def test_load_reason_is_explained(self):
        a = assess(40, 0, 0, 45_000)
        self.assertEqual(a.reasons, ("Wind 40 mph with 45,000 lb load",))


class CombinationTests(SimpleTestCase):
    def test_worst_condition_wins(self):
        a = assess(30, 0.6, 1.2, 10_000)
        self.assertEqual((a.wind, a.rain, a.snow, a.level), (M, S, H, S))
        self.assertEqual(a.reasons, ("Rain 0.60 in/hr",))

    def test_calm_weather_has_no_reasons(self):
        a = assess(5, 0, 0, 10_000)
        self.assertEqual(a.level, L)
        self.assertEqual(a.reasons, ())

    def test_score_always_floors_to_level(self):
        rng = random.Random(7)
        for _ in range(20_000):
            args = (rng.uniform(0, 70), rng.choice([0, rng.uniform(0, 1.5)]), rng.choice([0, rng.uniform(0, 4)]), rng.uniform(0, 80_000))
            a = assess(*args)
            self.assertEqual(int(a.score), a.level, args)
