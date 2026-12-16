"""Weather risk classification, exactly as specified in the assessment brief.

Levels are ordered integers so they can be compared, averaged and sorted:

    0 Low, 1 Moderate, 2 High, 3 Severe, 4 No Travel

Thresholds (brief, "Risk Rules"):

    Condition  Low        Moderate     High         Severe       No Travel
    Wind       <25 mph    25-34        35-44        45-54        >=55 mph
    Rain       <0.10 in/h 0.10-0.25    0.25-0.50    0.50-1.00    >1.00
    Snow       <0.5 in/h  0.5-1.0      1.0-2.0      2.0-3.0      >3.0

Load rules (brief):

    >=55 mph                  -> No Travel for any load
    45-54 mph and >30,000 lb  -> No Travel
    35-44 mph and >40,000 lb  -> Severe

Boundary choices (the brief's ranges touch, e.g. "0.10-0.25" and "0.25-0.50"):
values exactly on a shared boundary go to the HIGHER level, because a safety
tool should round towards caution. Wind bands are whole-mph bands, so they are
treated as half-open intervals: 34.6 mph is still Moderate, 35.0 is High.
The top of the Severe rain/snow band is inclusive (1.00 in/h is Severe, only
values strictly above 1.00 are No Travel), matching the ">1.00" wording.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from enum import IntEnum


class Risk(IntEnum):
    LOW = 0
    MODERATE = 1
    HIGH = 2
    SEVERE = 3
    NO_TRAVEL = 4

    @property
    def label(self) -> str:
        return RISK_LABELS[self]


RISK_LABELS = {
    Risk.LOW: "Low",
    Risk.MODERATE: "Moderate",
    Risk.HIGH: "High",
    Risk.SEVERE: "Severe",
    Risk.NO_TRAVEL: "No Travel",
}

# Load thresholds from the brief, in pounds.
NO_TRAVEL_LOAD_LB = 30_000  # with 45-54 mph wind
SEVERE_LOAD_LB = 40_000  # with 35-44 mph wind

# Lower edge of Moderate, High, Severe and No Travel for each condition.
WIND_EDGES = (25.0, 35.0, 45.0, 55.0)
RAIN_EDGES = (0.10, 0.25, 0.50, 1.00)
SNOW_EDGES = (0.5, 1.0, 2.0, 3.0)


def classify_wind(mph: float) -> Risk:
    if mph >= 55:
        return Risk.NO_TRAVEL
    if mph >= 45:
        return Risk.SEVERE
    if mph >= 35:
        return Risk.HIGH
    if mph >= 25:
        return Risk.MODERATE
    return Risk.LOW


def classify_rain(in_per_hr: float) -> Risk:
    if in_per_hr > 1.00:
        return Risk.NO_TRAVEL
    if in_per_hr >= 0.50:
        return Risk.SEVERE
    if in_per_hr >= 0.25:
        return Risk.HIGH
    if in_per_hr >= 0.10:
        return Risk.MODERATE
    return Risk.LOW


def classify_snow(in_per_hr: float) -> Risk:
    if in_per_hr > 3.0:
        return Risk.NO_TRAVEL
    if in_per_hr >= 2.0:
        return Risk.SEVERE
    if in_per_hr >= 1.0:
        return Risk.HIGH
    if in_per_hr >= 0.5:
        return Risk.MODERATE
    return Risk.LOW


def apply_load_rules(wind_mph: float, load_lb: float, wind_risk: Risk) -> Risk:
    """Raise the wind risk for heavy loads. Never lowers a level."""
    if wind_mph >= 55:
        return Risk.NO_TRAVEL
    if 45 <= wind_mph < 55 and load_lb > NO_TRAVEL_LOAD_LB:
        return max(wind_risk, Risk.NO_TRAVEL)
    if 35 <= wind_mph < 45 and load_lb > SEVERE_LOAD_LB:
        return max(wind_risk, Risk.SEVERE)
    return wind_risk


def band_fraction(value: float, edges: tuple[float, ...], level: Risk) -> float:
    """How far `value` sits inside the band of `level`, in [0, 0.99].

    Only used to draw smooth colour gradients; decisions use the integer level.
    """
    if level >= Risk.NO_TRAVEL:
        return 0.0
    lo = 0.0 if level == Risk.LOW else edges[level - 1]
    hi = edges[level]
    if hi <= lo:
        return 0.0
    return min(max((value - lo) / (hi - lo), 0.0), 0.99)


def _score(level: Risk, fraction: float) -> float:
    return 4.0 if level >= Risk.NO_TRAVEL else level + fraction


@dataclass(frozen=True)
class Assessment:
    level: Risk
    wind: Risk
    rain: Risk
    snow: Risk
    reasons: tuple[str, ...] = field(default_factory=tuple)
    # Continuous value in [0, 4] with int(score) == level, for heatmap colours.
    score: float = 0.0


def assess(wind_mph: float, rain_in_hr: float, snow_in_hr: float, load_lb: float) -> Assessment:
    """Overall risk at one point and time: the worst of wind (after load rules), rain and snow."""
    wind_base = classify_wind(wind_mph)
    wind = apply_load_rules(wind_mph, load_lb, wind_base)
    rain = classify_rain(rain_in_hr)
    snow = classify_snow(snow_in_hr)
    level = max(wind, rain, snow)

    reasons: list[str] = []
    if level > Risk.LOW:
        if wind == level:
            note = f"Wind {wind_mph:.0f} mph"
            if wind > wind_base:
                note += f" with {load_lb:,.0f} lb load"
            reasons.append(note)
        if rain == level:
            reasons.append(f"Rain {rain_in_hr:.2f} in/hr")
        if snow == level:
            reasons.append(f"Snow {snow_in_hr:.1f} in/hr")

    wind_score = _score(wind, band_fraction(wind_mph, WIND_EDGES, wind_base))
    rain_score = _score(rain, band_fraction(rain_in_hr, RAIN_EDGES, rain))
    snow_score = _score(snow, band_fraction(snow_in_hr, SNOW_EDGES, snow))
    score = max(wind_score, rain_score, snow_score)

    return Assessment(
        level=level, wind=wind, rain=rain, snow=snow, reasons=tuple(reasons), score=round(score, 3)
    )
