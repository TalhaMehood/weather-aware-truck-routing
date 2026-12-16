from django.test import SimpleTestCase

from routing.services.hos import stops, wall_clock

H = 3600


class HoursOfServiceTests(SimpleTestCase):
    def test_no_stops_in_the_first_eight_hours(self):
        self.assertEqual(wall_clock(8 * H), 8 * H)

    def test_thirty_minute_break_after_eight_hours(self):
        self.assertEqual(wall_clock(9 * H), 9.5 * H)

    def test_ten_hour_rest_after_eleven_hours(self):
        self.assertEqual(wall_clock(11 * H), 11.5 * H)  # arrives before resting
        self.assertEqual(wall_clock(12 * H), 22.5 * H)  # break + rest + 1 h of the next shift

    def test_second_shift_gets_its_own_break(self):
        self.assertEqual(wall_clock(20 * H), 20 * H + 2 * 0.5 * H + 10 * H)

    def test_disabled_means_non_stop(self):
        self.assertEqual(wall_clock(30 * H, enabled=False), 30 * H)
        self.assertEqual(stops(30 * H, enabled=False), [])

    def test_stop_list(self):
        got = [(s.kind, s.drive_s / H, s.start_s / H, s.end_s / H) for s in stops(25 * H)]
        self.assertEqual(
            got,
            [("break", 8, 8, 8.5), ("rest", 11, 11.5, 21.5), ("break", 19, 29.5, 30), ("rest", 22, 33, 43)],
        )

    def test_no_stop_exactly_at_the_destination(self):
        self.assertEqual([s.kind for s in stops(11 * H)], ["break"])
