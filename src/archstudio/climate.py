"""Climate facts from an EPW weather file, and sun geometry from latitude.

Standard library only. This is a baseline for early design: monthly
temperatures, degree days, irradiation and noon sun angles. Detailed daylight
and energy simulation belongs to Ladybug / EnergyPlus (see the integrations).
"""
from __future__ import annotations

import csv
import math
from pathlib import Path
from typing import Any

from .common import StudioError

MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"]
DECLINATION = {"Winter solstice (21 Dec)": -23.44, "Equinox (20 Mar / 22 Sep)": 0.0,
               "Summer solstice (21 Jun)": 23.44}


def parse_epw(path: Path) -> dict[str, Any]:
    with path.open("r", encoding="utf-8", errors="replace", newline="") as fh:
        rows = list(csv.reader(fh))
    if not rows or rows[0][0].upper() != "LOCATION":
        raise StudioError(f"{path.name} does not look like an EPW file (no LOCATION header).")
    loc = rows[0]
    data = [r for r in rows[8:] if len(r) > 15]
    if len(data) < 24 * 28:
        raise StudioError(f"{path.name} has too few data rows to be a weather year.")
    by_month: dict[int, list[float]] = {m: [] for m in range(1, 13)}
    ghi_month: dict[int, float] = {m: 0.0 for m in range(1, 13)}
    by_day: dict[tuple[int, int], list[float]] = {}
    for r in data:
        month, day = int(r[1]), int(r[2])
        temp = float(r[6])
        by_month[month].append(temp)
        by_day.setdefault((month, day), []).append(temp)
        ghi = float(r[13])
        if ghi < 9990:                       # 9999 marks missing data in EPW
            ghi_month[month] += ghi / 1000.0  # Wh/m2 per hour -> kWh/m2
    daily = [sum(v) / len(v) for v in by_day.values()]
    monthly = []
    for m in range(1, 13):
        temps = by_month[m]
        monthly.append({"month": MONTHS[m - 1], "mean_c": round(sum(temps) / len(temps), 1),
                        "min_c": round(min(temps), 1), "max_c": round(max(temps), 1),
                        "ghi_kwh_m2": round(ghi_month[m], 1)})
    all_temps = [t for v in by_month.values() for t in v]
    return {
        "source": path.name,
        "location": {"city": loc[1], "region": loc[2], "country": loc[3],
                     "latitude": float(loc[6]), "longitude": float(loc[7]),
                     "timezone": float(loc[8]), "elevation_m": float(loc[9])},
        "hours": len(data),
        "annual": {"mean_c": round(sum(all_temps) / len(all_temps), 1),
                   "min_c": round(min(all_temps), 1), "max_c": round(max(all_temps), 1),
                   "hdd18": round(sum(max(0.0, 18.0 - d) for d in daily)),
                   "cdd26": round(sum(max(0.0, d - 26.0) for d in daily)),
                   "ghi_kwh_m2": round(sum(ghi_month.values()))},
        "monthly": monthly,
    }


def sun_table(latitude: float) -> list[dict[str, Any]]:
    """Noon sun altitude and day length at the solstices and equinox."""
    rows = []
    for label, decl in DECLINATION.items():
        altitude = 90.0 - abs(latitude - decl)
        x = -math.tan(math.radians(latitude)) * math.tan(math.radians(decl))
        if x >= 1:
            hours = 0.0
        elif x <= -1:
            hours = 24.0
        else:
            hours = 2 * math.degrees(math.acos(x)) / 15.0
        rows.append({"date": label, "noon_altitude_deg": round(altitude, 1),
                     "day_length_h": round(hours, 1),
                     "noon_sun_due": "south" if latitude > decl else "north"})
    return rows
