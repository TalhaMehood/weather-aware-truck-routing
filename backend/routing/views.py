import logging

from django.conf import settings
from rest_framework import status
from rest_framework.decorators import api_view, throttle_classes
from rest_framework.response import Response
from rest_framework.throttling import AnonRateThrottle
from rest_framework.views import exception_handler as drf_exception_handler

from .serializers import PlanRequestSerializer
from .services import geocoding
from .services.geocoding import Place
from .services.http import UpstreamError
from .services.planner import TripRequest, plan_trip

log = logging.getLogger(__name__)


class PlanThrottle(AnonRateThrottle):
    """Planning fans out to the free routing and weather APIs, so keep it modest."""

    scope = "plan"
    rate = "12/min"


def exception_handler(exc, context):
    if isinstance(exc, UpstreamError):
        log.warning("Upstream failure from %s: %s", exc.service, exc.message)
        return Response({"error": exc.message, "service": exc.service}, status=status.HTTP_502_BAD_GATEWAY)
    response = drf_exception_handler(exc, context)
    if response is not None and isinstance(response.data, dict) and "error" not in response.data:
        response.data = {"error": "Please check the highlighted fields.", "fields": response.data}
    return response


@api_view(["GET"])
def health(request):
    return Response(
        {
            "status": "ok",
            "routing": settings.ROUTING_PROVIDER,
            "weather": settings.WEATHER_PROVIDER,
            "geocoder": settings.GEOCODER,
        }
    )


@api_view(["GET"])
def geocode(request):
    query = request.query_params.get("q", "")
    places = geocoding.search(query)
    return Response({"results": [p.as_dict() for p in places]})


@api_view(["POST"])
@throttle_classes([PlanThrottle])
def plan(request):
    serializer = PlanRequestSerializer(data=request.data)
    serializer.is_valid(raise_exception=True)
    data = serializer.validated_data
    trip = TripRequest(
        origin=Place(**data["origin"]),
        destination=Place(**data["destination"]),
        departure=data["departure"],
        load_lb=data["load_lb"],
        interval_mi=int(data["interval_mi"]),
        hos=data["hos"],
    )
    return Response(plan_trip(trip))
