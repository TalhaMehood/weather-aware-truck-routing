import json
from unittest import mock

from django.core.cache import cache
from django.test import SimpleTestCase, override_settings

from routing.services import routing
from routing.services.http import UpstreamError

DALLAS = (32.7767, -96.7970)
DENVER = (39.7392, -104.9903)
RAW = json.loads(routing.FIXTURE.read_text())["routes"]


@override_settings(TRUCK_MAX_SPEED_MPH=65)
class ParseTests(SimpleTestCase):
    def test_fixture_route_matches_osrm_totals(self):
        route = routing.parse_osrm_route(RAW[0])
        self.assertAlmostEqual(route.distance_mi, RAW[0]["distance"] / 1609.344, delta=2)
        # Truck time can only be slower than the car time OSRM reports.
        car_s = sum(RAW[0]["legs"][0]["annotation"]["duration"])
        self.assertGreaterEqual(route.duration_s, car_s - 1)

    def test_truck_speed_cap(self):
        self.assertAlmostEqual(routing.truck_seconds(65, 3000), 3600)  # 78 mph by car -> 65 mph by truck
        self.assertEqual(routing.truck_seconds(10, 900), 900)  # 40 mph is already below the cap

    def test_two_leg_via_route_annotations_line_up(self):
        # OSRM joins legs without repeating the via point in the overview geometry.
        raw = json.loads(json.dumps(RAW[2]))
        ann = raw["legs"][0]["annotation"]
        k = len(ann["distance"]) // 2
        raw["legs"] = [
            {"summary": "US 287, I 40", "annotation": {"distance": ann["distance"][:k], "duration": ann["duration"][:k]}},
            {"summary": "I 40, I 25", "annotation": {"distance": ann["distance"][k:], "duration": ann["duration"][k:]}},
        ]
        route = routing.parse_osrm_route(raw, source="via point")
        single = routing.parse_osrm_route(RAW[2])
        self.assertEqual(route.seg_mi, single.seg_mi)
        self.assertEqual(route.roads, "US 287, I 40, I 25")

    def test_misaligned_annotations_fall_back_to_average_speed(self):
        raw = json.loads(json.dumps(RAW[0]))
        raw["legs"][0]["annotation"]["distance"] = raw["legs"][0]["annotation"]["distance"][:-5]
        route = routing.parse_osrm_route(raw)
        self.assertEqual(len(route.seg_mi), len(route.points) - 1)


@override_settings(ROUTING_PROVIDER="osrm", OSRM_MIN_INTERVAL_S=0)
class ThirdRouteTests(SimpleTestCase):
    def setUp(self):
        cache.clear()

    def test_adds_a_via_route_when_osrm_returns_two(self):
        def fake(points, alternatives):
            if len(points) == 2:
                return RAW[:2]
            return [RAW[2]]

        with mock.patch.object(routing, "_osrm_request", side_effect=fake):
            routes, notes = routing.get_routes(DALLAS, DENVER)
        self.assertEqual([r.id for r in routes], ["A", "B", "C"])
        self.assertEqual(sorted(r.source for r in routes), ["osrm", "osrm", "via point"])
        self.assertEqual(notes, [])
        self.assertEqual(routes, sorted(routes, key=lambda r: r.duration_s))

    def test_never_returns_more_than_three_routes(self):
        # OSRM can answer alternatives=3 with four routes.
        shifted = json.loads(json.dumps(RAW[2]))
        shifted["geometry"]["coordinates"] = [[lon + 0.5, lat] for lon, lat in shifted["geometry"]["coordinates"]]
        with mock.patch.object(routing, "_osrm_request", return_value=RAW + [shifted]):
            routes, _ = routing.get_routes(DALLAS, DENVER)
        self.assertEqual(len(routes), 3)

    def test_rejects_via_routes_that_copy_an_existing_route(self):
        def fake(points, alternatives):
            return RAW[:2] if len(points) == 2 else [RAW[0]]

        with mock.patch.object(routing, "_osrm_request", side_effect=fake):
            routes, notes = routing.get_routes(DALLAS, DENVER)
        self.assertEqual(len(routes), 2)
        self.assertIn("Only 2", notes[0])

    def test_upstream_failure_is_reported(self):
        with mock.patch.object(routing, "_osrm_request", side_effect=UpstreamError("OSRM router", "down")):
            with self.assertRaises(UpstreamError):
                routing.get_routes(DALLAS, DENVER)


@override_settings(ROUTING_PROVIDER="fixture")
class FixtureProviderTests(SimpleTestCase):
    def test_only_serves_dallas_to_denver(self):
        routes, _ = routing.get_routes(DALLAS, DENVER)
        self.assertEqual(len(routes), 3)
        with self.assertRaises(UpstreamError):
            routing.get_routes((41.88, -87.63), DENVER)
