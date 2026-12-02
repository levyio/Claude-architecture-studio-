"""The canonical building model.

One JSON document that every program in the studio reads from or writes to.
It is deliberately small and explicit:

  * Units are millimetres. Angles are degrees.
  * Right-handed axes: +X east, +Y north, +Z up. Origin is the inside
    south-west corner of the first space unless the project says otherwise.
  * Every element has a stable `id` that survives export to IFC, DXF and Blender.
  * Every element carries `provenance`: where the geometry came from and how far
    it can be trusted. `status` is one of
        measured  - taken from a survey, scan or tape, with a recorded source
        inferred  - estimated (for example from photographs); NOT a dimension
        approved  - a person has confirmed it
        designed  - proposed geometry authored as part of the design; its
                    dimensions are the design intent, not a record of what exists
        synthetic - generated test or reference geometry
    A single photograph cannot guarantee accurate dimensions, so anything
    reconstructed from imagery starts as `inferred` with a confidence below 1.
"""
from __future__ import annotations

import math
from pathlib import Path
from typing import Any

from ..common import StudioError, now_iso, read_json, write_json

SCHEMA_VERSION = "1.0"
PROVENANCE_STATUSES = ("measured", "inferred", "approved", "designed", "synthetic")
MODEL_FILE = "03_model/building.model.json"


def provenance(status: str = "inferred", source: str = "", confidence: float = 0.5,
               note: str = "") -> dict[str, Any]:
    if status not in PROVENANCE_STATUSES:
        raise StudioError(f"provenance status must be one of {PROVENANCE_STATUSES}")
    return {"status": status, "source": source, "confidence": round(float(confidence), 3),
            "note": note}


# ── Geometry helpers ─────────────────────────────────────────────────────────

def wall_length(wall: dict) -> float:
    (x1, y1), (x2, y2) = wall["start"], wall["end"]
    return math.hypot(x2 - x1, y2 - y1)


def wall_axes(wall: dict) -> tuple[tuple[float, float], tuple[float, float]]:
    """Unit direction along the wall and its left-hand normal."""
    (x1, y1), (x2, y2) = wall["start"], wall["end"]
    length = math.hypot(x2 - x1, y2 - y1) or 1.0
    ux, uy = (x2 - x1) / length, (y2 - y1) / length
    return (ux, uy), (-uy, ux)


def wall_outline(wall: dict) -> list[tuple[float, float]]:
    """The four plan corners of the wall body (centreline ± half thickness)."""
    (ux, uy), (nx, ny) = wall_axes(wall)
    h = wall["thickness"] / 2
    (x1, y1), (x2, y2) = wall["start"], wall["end"]
    return [(x1 + nx * h, y1 + ny * h), (x2 + nx * h, y2 + ny * h),
            (x2 - nx * h, y2 - ny * h), (x1 - nx * h, y1 - ny * h)]


def opening_outline(wall: dict, opening: dict) -> list[tuple[float, float]]:
    (ux, uy), (nx, ny) = wall_axes(wall)
    h = wall["thickness"] / 2
    x0, y0 = wall["start"]
    a = opening["offset"] - opening["width"] / 2
    b = opening["offset"] + opening["width"] / 2
    pa = (x0 + ux * a, y0 + uy * a)
    pb = (x0 + ux * b, y0 + uy * b)
    return [(pa[0] + nx * h, pa[1] + ny * h), (pb[0] + nx * h, pb[1] + ny * h),
            (pb[0] - nx * h, pb[1] - ny * h), (pa[0] - nx * h, pa[1] - ny * h)]


def polygon_area(poly: list) -> float:
    """Shoelace area in square millimetres (always positive)."""
    total = 0.0
    for i, (x1, y1) in enumerate(poly):
        x2, y2 = poly[(i + 1) % len(poly)]
        total += x1 * y2 - x2 * y1
    return abs(total) / 2


def polygon_perimeter(poly: list) -> float:
    return sum(math.dist(poly[i], poly[(i + 1) % len(poly)]) for i in range(len(poly)))


def polygon_centroid(poly: list) -> tuple[float, float]:
    a = cx = cy = 0.0
    for i, (x1, y1) in enumerate(poly):
        x2, y2 = poly[(i + 1) % len(poly)]
        cross = x1 * y2 - x2 * y1
        a += cross
        cx += (x1 + x2) * cross
        cy += (y1 + y2) * cross
    if abs(a) < 1e-9:
        xs, ys = [p[0] for p in poly], [p[1] for p in poly]
        return sum(xs) / len(xs), sum(ys) / len(ys)
    return cx / (3 * a), cy / (3 * a)


def bounds(model: dict) -> tuple[float, float, float, float]:
    pts: list[tuple[float, float]] = []
    for wall in model.get("walls", []):
        pts.extend(wall_outline(wall))
    for space in model.get("spaces", []):
        pts.extend(tuple(p) for p in space["polygon"])
    if not pts:
        raise StudioError("The model has no geometry yet.")
    xs, ys = [p[0] for p in pts], [p[1] for p in pts]
    return min(xs), min(ys), max(xs), max(ys)


# ── Builders ─────────────────────────────────────────────────────────────────

def empty_model(name: str = "Building") -> dict[str, Any]:
    return {
        "schema_version": SCHEMA_VERSION,
        "name": name,
        "units": {"length": "mm", "angle": "deg"},
        "axes": {"x": "east", "y": "north", "z": "up", "handedness": "right"},
        "created": now_iso(),
        "levels": [], "spaces": [], "walls": [], "openings": [], "slabs": [],
    }


def rect_room_model(width: float = 5000, depth: float = 4000, height: float = 2700,
                    wall_thickness: float = 200, name: str = "Reference room",
                    space_name: str = "Room", function: str = "living",
                    door_width: float = 900, door_height: float = 2100,
                    window_width: float = 1500, window_height: float = 1200,
                    window_sill: float = 900, slab_thickness: float = 200,
                    status: str = "synthetic", source: str = "synthetic:reference-room",
                    confidence: float = 1.0) -> dict[str, Any]:
    """One rectangular room, door centred in the south wall, window centred north.

    `width` x `depth` are INTERNAL clear dimensions. South and north walls run
    the full external length; east and west walls butt between them, so wall
    solids never overlap and quantities are exact.
    """
    for label, value in (("width", width), ("depth", depth), ("height", height),
                         ("wall_thickness", wall_thickness)):
        if value <= 0:
            raise StudioError(f"{label} must be positive (got {value})")
    w, d, t = float(width), float(depth), float(wall_thickness)
    prov = provenance(status, source, confidence)
    model = empty_model(name)
    model["levels"].append({"id": "L00", "name": "Ground floor", "elevation": 0.0,
                            "height": float(height)})
    model["spaces"].append({"id": "SP-001", "name": space_name, "level": "L00",
                            "function": function,
                            "polygon": [[0, 0], [w, 0], [w, d], [0, d]],
                            "provenance": prov})
    walls = [
        ("W-001", "south", [-t, -t / 2], [w + t, -t / 2]),
        ("W-002", "east", [w + t / 2, 0], [w + t / 2, d]),
        ("W-003", "north", [w + t, d + t / 2], [-t, d + t / 2]),
        ("W-004", "west", [-t / 2, d], [-t / 2, 0]),
    ]
    for wid, side, start, end in walls:
        model["walls"].append({"id": wid, "name": f"{side.title()} wall", "level": "L00",
                               "start": start, "end": end, "thickness": t,
                               "height": float(height), "external": True,
                               "provenance": prov})
    long_wall = w + 2 * t
    if door_width:
        model["openings"].append({"id": "D-001", "type": "door", "wall": "W-001",
                                  "offset": long_wall / 2, "width": float(door_width),
                                  "height": float(door_height), "sill": 0.0,
                                  "provenance": prov})
    if window_width:
        model["openings"].append({"id": "WN-001", "type": "window", "wall": "W-003",
                                  "offset": long_wall / 2, "width": float(window_width),
                                  "height": float(window_height),
                                  "sill": float(window_sill), "provenance": prov})
    model["slabs"].append({"id": "SL-001", "name": "Floor slab", "level": "L00",
                           "polygon": [[-t, -t], [w + t, -t], [w + t, d + t], [-t, d + t]],
                           "thickness": float(slab_thickness), "provenance": prov})
    return model


# ── Validation and facts ─────────────────────────────────────────────────────

def validate_model(model: dict) -> list[str]:
    """Return a list of problems. An empty list means the model is usable.

    Two layers: the published JSON Schema (shape, types, positive sizes), then
    the geometric rules a schema cannot express (openings fit their walls,
    ids are unique, levels exist).
    """
    from ..contracts import problems as schema_problems
    problems = [f"schema: {p}" for p in schema_problems("building-model", model)]
    try:
        problems += _geometry_problems(model)
    except (KeyError, TypeError, IndexError, ValueError) as exc:
        if not problems:                 # malformed in a way the schema did not catch
            problems.append(f"malformed model: {type(exc).__name__}: {exc}")
    return problems


def _geometry_problems(model: dict) -> list[str]:
    problems: list[str] = []
    ids: set[str] = set()
    for group in ("levels", "spaces", "walls", "openings", "slabs"):
        for item in model.get(group, []):
            item_id = item.get("id")
            if not item_id:
                problems.append(f"{group}: an element has no id")
            elif item_id in ids:
                problems.append(f"duplicate id {item_id}")
            ids.add(item_id)
    if model.get("units", {}).get("length") != "mm":
        problems.append("units.length must be 'mm'")
    levels = {lv["id"] for lv in model.get("levels", [])}
    walls = {w["id"]: w for w in model.get("walls", [])}
    for wall in walls.values():
        if wall.get("level") not in levels:
            problems.append(f"{wall['id']}: unknown level {wall.get('level')!r}")
        if wall_length(wall) <= 0:
            problems.append(f"{wall['id']}: zero length")
        if wall.get("thickness", 0) <= 0 or wall.get("height", 0) <= 0:
            problems.append(f"{wall['id']}: thickness and height must be positive")
    for op in model.get("openings", []):
        wall = walls.get(op.get("wall"))
        if not wall:
            problems.append(f"{op.get('id')}: host wall {op.get('wall')!r} not found")
            continue
        if op["width"] <= 0 or op["height"] <= 0 or op.get("sill", 0) < 0:
            problems.append(f"{op['id']}: width and height must be positive and sill cannot be negative")
            continue
        half = op["width"] / 2
        if op["offset"] - half < 0 or op["offset"] + half > wall_length(wall) + 1e-6:
            problems.append(f"{op['id']}: does not fit inside wall {wall['id']}")
        if op.get("sill", 0) + op["height"] > wall["height"] + 1e-6:
            problems.append(f"{op['id']}: head is above the top of wall {wall['id']}")
        if op.get("type") not in ("door", "window"):
            problems.append(f"{op['id']}: type must be door or window")
    for slab in model.get("slabs", []):
        if slab.get("level") not in levels:
            problems.append(f"{slab.get('id')}: unknown level {slab.get('level')!r}")
        elif len(slab.get("polygon", [])) >= 3 and polygon_area(slab["polygon"]) <= 0:
            problems.append(f"{slab['id']}: zero area")
    by_wall: dict[str, list[dict]] = {}
    for op in model.get("openings", []):
        if op.get("wall") in walls and op.get("width", 0) > 0 and op.get("height", 0) > 0:
            by_wall.setdefault(op["wall"], []).append(op)
    for ops in by_wall.values():
        for i, a in enumerate(ops):
            for b in ops[i + 1:]:
                along = min(a["offset"] + a["width"] / 2, b["offset"] + b["width"] / 2) - max(
                    a["offset"] - a["width"] / 2, b["offset"] - b["width"] / 2)
                up = min(a.get("sill", 0) + a["height"], b.get("sill", 0) + b["height"]) - max(
                    a.get("sill", 0), b.get("sill", 0))
                if along > 1e-6 and up > 1e-6:      # they share wall area: quantities would be wrong
                    problems.append(f"{a['id']} and {b['id']} overlap on wall {a['wall']}")
    for space in model.get("spaces", []):
        if len(space.get("polygon", [])) < 3:
            problems.append(f"{space.get('id')}: polygon needs at least 3 points")
        elif polygon_area(space["polygon"]) <= 0:
            problems.append(f"{space['id']}: zero area")
        if space.get("level") not in levels:
            problems.append(f"{space.get('id')}: unknown level {space.get('level')!r}")
    for group in ("spaces", "walls", "openings", "slabs"):
        for item in model.get(group, []):
            status = (item.get("provenance") or {}).get("status")
            if status not in PROVENANCE_STATUSES:
                problems.append(f"{item.get('id')}: provenance.status missing or invalid")
    return problems


def model_facts(model: dict) -> dict[str, Any]:
    """Quantities derived from the model. Areas in m2, lengths in m, volumes in m3."""
    walls = {w["id"]: w for w in model.get("walls", [])}
    spaces = []
    for sp in model.get("spaces", []):
        spaces.append({"id": sp["id"], "name": sp["name"], "level": sp["level"],
                       "function": sp.get("function", ""),
                       "area_m2": round(polygon_area(sp["polygon"]) / 1e6, 3),
                       "perimeter_m": round(polygon_perimeter(sp["polygon"]) / 1e3, 3),
                       "provenance": sp["provenance"]["status"]})
    opening_area: dict[str, float] = {}
    for op in model.get("openings", []):
        opening_area[op["wall"]] = opening_area.get(op["wall"], 0) + op["width"] * op["height"]
    wall_rows = []
    for w in walls.values():
        length = wall_length(w)
        gross = length * w["height"]
        net = gross - opening_area.get(w["id"], 0)
        wall_rows.append({"id": w["id"], "name": w.get("name", ""),
                          "length_m": round(length / 1e3, 3),
                          "thickness_mm": w["thickness"], "height_mm": w["height"],
                          "gross_area_m2": round(gross / 1e6, 3),
                          "net_area_m2": round(net / 1e6, 3),
                          "net_volume_m3": round(net * w["thickness"] / 1e9, 3),
                          "external": bool(w.get("external")),
                          "provenance": w["provenance"]["status"]})
    statuses: dict[str, int] = {}
    for group in ("spaces", "walls", "openings", "slabs"):
        for item in model.get(group, []):
            s = item["provenance"]["status"]
            statuses[s] = statuses.get(s, 0) + 1
    x0, y0, x1, y1 = bounds(model)
    return {
        "name": model.get("name", ""),
        "spaces": spaces,
        "walls": wall_rows,
        "doors": [o for o in model.get("openings", []) if o["type"] == "door"],
        "windows": [o for o in model.get("openings", []) if o["type"] == "window"],
        "totals": {
            "net_internal_area_m2": round(sum(s["area_m2"] for s in spaces), 3),
            "wall_length_m": round(sum(w["length_m"] for w in wall_rows), 3),
            "wall_net_area_m2": round(sum(w["net_area_m2"] for w in wall_rows), 3),
            "wall_net_volume_m3": round(sum(w["net_volume_m3"] for w in wall_rows), 3),
            "slab_area_m2": round(sum(polygon_area(s["polygon"]) for s in model.get("slabs", [])) / 1e6, 3),
            "external_width_mm": round(x1 - x0, 1),
            "external_depth_mm": round(y1 - y0, 1),
            "door_count": sum(1 for o in model.get("openings", []) if o["type"] == "door"),
            "window_count": sum(1 for o in model.get("openings", []) if o["type"] == "window"),
        },
        "provenance_counts": statuses,
        "dimensionally_reliable": set(statuses) <= {"measured", "approved", "designed", "synthetic"},
    }


def load_model(project: Path) -> dict:
    path = project / MODEL_FILE
    model = read_json(path)
    if model is None:
        raise StudioError(
            f"No building model yet ({MODEL_FILE}). Create one with "
            "`studio model room` or let the survey/concept tasks produce it.")
    return model


def save_model(project: Path, model: dict) -> Path:
    problems = validate_model(model)
    if problems:
        raise StudioError("Model rejected:\n  - " + "\n  - ".join(problems))
    model["modified"] = now_iso()
    path = project / MODEL_FILE
    write_json(path, model)
    return path
