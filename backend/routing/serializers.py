from datetime import datetime, timedelta, timezone

from django.conf import settings
from django.utils.dateparse import parse_datetime
from rest_framework import serializers

from .services.geo import haversine_mi

MAX_DAYS_AHEAD = 7  # forecasts beyond a week are not useful for go / no-go decisions
GRACE_MINUTES = 15


class PlaceSerializer(serializers.Serializer):
    label = serializers.CharField(max_length=200)
    lat = serializers.FloatField(min_value=-90, max_value=90)
    lon = serializers.FloatField(min_value=-180, max_value=180)


class AwareDateTimeField(serializers.DateTimeField):
    """Refuses times without a UTC offset instead of silently assuming UTC."""

    def to_internal_value(self, value):
        if isinstance(value, str):
            parsed = parse_datetime(value.strip())
            if parsed is not None and parsed.tzinfo is None:
                raise serializers.ValidationError(
                    "Include a time zone offset, for example 2026-12-17T08:00:00-06:00."
                )
        return super().to_internal_value(value)


class PlanRequestSerializer(serializers.Serializer):
    origin = PlaceSerializer()
    destination = PlaceSerializer()
    departure = AwareDateTimeField(
        help_text="ISO 8601 with a UTC offset, e.g. 2026-12-17T08:00:00-06:00"
    )
    load_lb = serializers.FloatField(min_value=0, max_value=settings.MAX_LOAD_LB)
    interval_mi = serializers.ChoiceField(choices=[10, 25, 50])
    hos = serializers.BooleanField(
        default=True, help_text="Add FMCSA driver breaks (30 min after 8 h, 10 h off after 11 h) to the ETAs."
    )

    def validate_departure(self, value: datetime) -> datetime:
        now = datetime.now(timezone.utc)
        if value < now - timedelta(minutes=GRACE_MINUTES):
            raise serializers.ValidationError("Departure is in the past. Pick a time from now on.")
        if value > now + timedelta(days=MAX_DAYS_AHEAD):
            raise serializers.ValidationError(f"Departure must be within the next {MAX_DAYS_AHEAD} days (forecast range).")
        return value

    def validate(self, attrs):
        o, d = attrs["origin"], attrs["destination"]
        if haversine_mi((o["lat"], o["lon"]), (d["lat"], d["lon"])) < 5:
            raise serializers.ValidationError({"destination": "Origin and destination are less than 5 miles apart."})
        return attrs
