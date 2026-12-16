from unittest import mock

from django.test import SimpleTestCase

from routing.services import http


class FakeResponse:
    def __init__(self, status, body):
        self.status_code = status
        self._body = body

    def json(self):
        return self._body


class HttpTests(SimpleTestCase):
    def test_rate_limit_has_a_clear_message(self):
        with mock.patch.object(http.session(), "get", return_value=FakeResponse(429, {"reason": "Too many"})):
            with self.assertRaisesMessage(http.UpstreamError, "rate limiting"):
                http.get_json("Open-Meteo forecast", "https://example.test")

    def test_api_reason_is_passed_on(self):
        body = {"error": True, "reason": "Parameter 'end_hour' is out of allowed range"}
        with mock.patch.object(http.session(), "get", return_value=FakeResponse(400, body)):
            with self.assertRaisesMessage(http.UpstreamError, "out of allowed range"):
                http.get_json("Open-Meteo forecast", "https://example.test")
