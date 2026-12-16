"""Driver hours of service, simplified, so ETAs reflect when the truck is really there.

FMCSA rules for property-carrying drivers that matter on a single trip:

* a 30 minute break after 8 hours of driving, and
* at most 11 hours of driving, then 10 hours off duty.

Not modelled: the 14 hour on-duty window, the 60/70 hour weekly limits,
loading time and fuel stops. With `enabled=False` the truck drives non-stop.

All functions take DRIVING seconds (from the route) and return WALL-CLOCK
seconds after departure.
"""

from __future__ import annotations

import math
from dataclasses import dataclass

DRIVE_BEFORE_BREAK_S = 8 * 3600
BREAK_S = 30 * 60
DRIVE_PER_SHIFT_S = 11 * 3600
REST_S = 10 * 3600


@dataclass(frozen=True)
class Stop:
    kind: str  # "break" or "rest"
    drive_s: float  # driving time at which the stop starts
    start_s: float  # wall-clock seconds after departure
    end_s: float

    @property
    def label(self) -> str:
        return "30 min break" if self.kind == "break" else "10 h rest"


def wall_clock(drive_s: float, enabled: bool = True) -> float:
    """Elapsed time when the truck has driven `drive_s`, including stops taken before it.

    A stop is only taken if driving continues past it, so a point reached at
    exactly 8 h or 11 h of driving is reached before that stop.
    """
    if not enabled or drive_s <= 0:
        return max(drive_s, 0.0)
    shifts_done = math.ceil(drive_s / DRIVE_PER_SHIFT_S) - 1
    in_shift = drive_s - shifts_done * DRIVE_PER_SHIFT_S
    elapsed = drive_s + shifts_done * (BREAK_S + REST_S)
    if in_shift > DRIVE_BEFORE_BREAK_S:
        elapsed += BREAK_S
    return elapsed


def stops(total_drive_s: float, enabled: bool = True) -> list[Stop]:
    """Every break and rest taken before the destination is reached."""
    if not enabled:
        return []
    out: list[Stop] = []
    shift = 0
    while True:
        base = shift * DRIVE_PER_SHIFT_S
        brk = base + DRIVE_BEFORE_BREAK_S
        rest = base + DRIVE_PER_SHIFT_S
        if brk >= total_drive_s:
            break
        start = wall_clock(brk)
        out.append(Stop("break", brk, start, start + BREAK_S))
        if rest >= total_drive_s:
            break
        start = wall_clock(rest)
        out.append(Stop("rest", rest, start, start + REST_S))
        shift += 1
    return out
