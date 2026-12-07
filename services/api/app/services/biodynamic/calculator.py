"""
Zero-cost local Maria Thun Biodynamic Calendar astronomical calculator.

Computes the Moon's sidereal ecliptic longitude using Jean Meeus's lunar theory
with Lahiri ayanamsa (~24.15 deg in 2026) and maps each of the 12 sidereal signs
to Maria Thun's 4 elements:
  - Fire  (Aries, Leo, Sagittarius)         -> fruit
  - Earth (Taurus, Virgo, Capricorn)        -> root
  - Air   (Gemini, Libra, Aquarius)         -> flower
  - Water (Cancer, Scorpio, Pisces)         -> leaf

Also marks lunar ascending/descending node crossings (within +/- 2.5 deg of
ecliptic latitude 0 near the node) as 'unfavorable'.
"""

import math
from dataclasses import dataclass
from datetime import UTC, datetime, timedelta

SIDEREAL_SIGNS: list[tuple[str, str]] = [
    ("Aries", "fruit"),
    ("Taurus", "root"),
    ("Gemini", "flower"),
    ("Cancer", "leaf"),
    ("Leo", "fruit"),
    ("Virgo", "root"),
    ("Libra", "flower"),
    ("Scorpio", "leaf"),
    ("Sagittarius", "fruit"),
    ("Capricorn", "root"),
    ("Aquarius", "flower"),
    ("Pisces", "leaf"),
]


@dataclass(frozen=True)
class BiodynamicInterval:
    start_time_utc: datetime
    end_time_utc: datetime
    day_type: str
    zodiac_sign: str


def _julian_day(dt_utc: datetime) -> float:
    dt = dt_utc.astimezone(UTC)
    y = dt.year
    m = dt.month
    d = dt.day + (dt.hour + (dt.minute + dt.second / 60.0) / 60.0) / 24.0
    if m <= 2:
        y -= 1
        m += 12
    a = y // 100
    b = 2 - a + a // 4
    return math.floor(365.25 * (y + 4716)) + math.floor(30.6001 * (m + 1)) + d + b - 1524.5


def _moon_tropical_longitude_and_node(dt_utc: datetime) -> tuple[float, float, float]:
    """Return (tropical_lon_deg, mean_node_lon_deg, lahiri_ayanamsa_deg)."""
    jd = _julian_day(dt_utc)
    t = (jd - 2451545.0) / 36525.0

    # Mean longitude of the Moon (L')
    lp = (218.3164477 + 481267.88123421 * t) % 360.0
    # Mean elongation of the Moon (D)
    d = math.radians((297.8501921 + 445267.1114034 * t) % 360.0)
    # Sun's mean anomaly (M)
    m = math.radians((357.5291092 + 35999.0502909 * t) % 360.0)
    # Moon's mean anomaly (M')
    mp = math.radians((134.9633964 + 477198.8675055 * t) % 360.0)
    # Moon's argument of latitude (F)
    f = math.radians((93.2720950 + 483202.0175233 * t) % 360.0)

    # Major periodic perturbations (Meeus Ch. 47)
    lon_corr = (
        6.288774 * math.sin(mp)
        + 1.274027 * math.sin(2 * d - mp)
        + 0.658314 * math.sin(2 * d)
        + 0.213618 * math.sin(2 * mp)
        - 0.185116 * math.sin(m)
        - 0.114332 * math.sin(2 * f)
        + 0.058793 * math.sin(2 * d - 2 * mp)
        + 0.057066 * math.sin(2 * d - m - mp)
        + 0.053322 * math.sin(2 * d + mp)
        + 0.045758 * math.sin(2 * d - m)
    )
    tropical_lon = (lp + lon_corr) % 360.0

    # Mean longitude of ascending node (Omega)
    omega = (125.04452 - 1934.136261 * t) % 360.0

    # Lahiri ayanamsa (approx 23.853 deg at J2000 + 50.29"/yr precession)
    years_since_j2000 = (jd - 2451545.0) / 365.25
    ayanamsa = 23.853 + (50.29 / 3600.0) * years_since_j2000

    return tropical_lon, omega, ayanamsa


def _angular_diff(a: float, b: float) -> float:
    diff = abs(a - b) % 360.0
    return min(diff, 360.0 - diff)


def evaluate_biodynamic_at(dt_utc: datetime) -> tuple[str, str]:
    """Return (day_type, zodiac_sign) at a given UTC timestamp."""
    tropical_lon, omega, ayanamsa = _moon_tropical_longitude_and_node(dt_utc)
    sidereal_lon = (tropical_lon - ayanamsa) % 360.0
    sign_idx = int(sidereal_lon // 30.0) % 12
    zodiac_sign, day_type = SIDEREAL_SIGNS[sign_idx]

    # Lunar ascending or descending node crossing (~ +/- 2.0 deg window)
    if _angular_diff(tropical_lon, omega) < 2.0 or _angular_diff(tropical_lon, (omega + 180.0) % 360.0) < 2.0:
        return "unfavorable", zodiac_sign

    return day_type, zodiac_sign


def generate_biodynamic_schedule(
    start_utc: datetime,
    end_utc: datetime,
    step_minutes: int = 10,
) -> list[BiodynamicInterval]:
    """
    Generate contiguous biodynamic intervals with 1-minute boundary refinement.
    """
    current = start_utc.astimezone(UTC).replace(second=0, microsecond=0)
    end = end_utc.astimezone(UTC).replace(second=0, microsecond=0)

    intervals: list[BiodynamicInterval] = []
    cur_type, cur_sign = evaluate_biodynamic_at(current)
    seg_start = current
    step = timedelta(minutes=step_minutes)

    t = current + step
    while t <= end:
        next_type, next_sign = evaluate_biodynamic_at(t)
        if (next_type, next_sign) != (cur_type, cur_sign):
            # Binary search exact minute transition between t - step and t
            lo = t - step
            hi = t
            while (hi - lo) > timedelta(minutes=1):
                mid = lo + (hi - lo) // 2
                mid = mid.replace(second=0, microsecond=0)
                if mid <= lo:
                    break
                if evaluate_biodynamic_at(mid) == (cur_type, cur_sign):
                    lo = mid
                else:
                    hi = mid
            intervals.append(
                BiodynamicInterval(
                    start_time_utc=seg_start,
                    end_time_utc=hi,
                    day_type=cur_type,
                    zodiac_sign=cur_sign,
                )
            )
            seg_start = hi
            cur_type, cur_sign = next_type, next_sign
        t += step

    if seg_start < end:
        intervals.append(
            BiodynamicInterval(
                start_time_utc=seg_start,
                end_time_utc=end,
                day_type=cur_type,
                zodiac_sign=cur_sign,
            )
        )
    return intervals
