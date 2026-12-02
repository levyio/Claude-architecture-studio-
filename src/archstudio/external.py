"""Optional cross-checks with third-party command-line tools.

These run only when the user has switched the tool on (`studio tools enable
archlang ifc-lite`), because `npx` downloads the package from the npm
registry on first use. Versions are pinned in the integration registry.
Everything here is an independent second opinion on files the studio already
produced; nothing depends on it.
"""
from __future__ import annotations

import json
import math
import shutil
import subprocess
from pathlib import Path
from typing import Any

from .common import read_json
from .geometry.model import polygon_area
from .paths import profile_path
from .registry import integration


def enabled(tool_id: str) -> bool:
    profile = read_json(profile_path(), {}) or {}
    return tool_id in profile.get("enabled_tools", [])


def _npx(package: str, args: list[str], cwd: Path, timeout: int = 180) -> subprocess.CompletedProcess:
    npx = shutil.which("npx")
    if not npx:
        raise FileNotFoundError("npx (Node.js) is not installed")
    from . import secrets
    # A third-party package: it gets the ordinary environment, never the studio's own secrets.
    return subprocess.run([npx, "-y", package, *args], cwd=str(cwd), capture_output=True,
                          text=True, timeout=timeout, env=secrets.child_env([]))


def _pinned(tool_id: str) -> str:
    entry = integration(tool_id)
    return f"{entry['package']['name']}@{entry['package']['version']}"


def archlang_source(model: dict) -> str | None:
    """ArchLang source for the model, or None when the model is outside what this
    adapter covers (it handles axis-aligned rectangular rooms on one level)."""
    spaces = model.get("spaces", [])
    if not spaces or len(model.get("levels", [])) != 1:
        return None
    boxes = {}
    for sp in spaces:
        xs = sorted({p[0] for p in sp["polygon"]})
        ys = sorted({p[1] for p in sp["polygon"]})
        if len(sp["polygon"]) != 4 or len(xs) != 2 or len(ys) != 2:
            return None
        boxes[sp["id"]] = (xs[0], ys[0], xs[1], ys[1], sp)
    y_top = max(b[3] for b in boxes.values())
    walls = {w["id"]: w for w in model["walls"]}
    thickness = max((w["thickness"] for w in walls.values() if w.get("external")), default=200)
    uses = {"living", "kitchen", "dining", "bedroom", "bath", "wc", "hall", "circulation",
            "storage", "utility", "office", "entry", "garage"}
    lines = [f'plan "{model.get("name", "Plan")}" {{', "  units mm", "  grid 50", "  north up",
             "  dims auto all"]
    ids = {}
    for sid, (x0, y0, x1, y1, sp) in boxes.items():
        rid = "r" + "".join(ch for ch in sid.lower() if ch.isalnum())
        ids[sid] = rid
        use = sp.get("function", "")
        lines.append(f'  room id={rid} at ({x0:.0f},{y_top - y1:.0f}) size {x1 - x0:.0f}x{y1 - y0:.0f} '
                     f'label "{sp["name"]}"' + (f" uses {use}" if use in uses else ""))
    lines.append(f"  walls from rooms exterior {thickness:.0f} partition 100")
    for op in model.get("openings", []):
        wall = walls[op["wall"]]
        (wx0, wy0), (wx1, wy1) = wall["start"], wall["end"]
        horizontal = abs(wy0 - wy1) < 1e-6
        placed = False
        if not wall.get("external"):
            # A partition: the opening joins the two rooms whose shared edge the wall sits on.
            line = wy0 if horizontal else wx0
            lo, hi = sorted((wx0, wx1) if horizontal else (wy0, wy1))
            sharing = [sid for sid, (x0, y0, x1, y1, _) in boxes.items()
                       if (abs(line - y0) < 1 or abs(line - y1) < 1 if horizontal else abs(line - x0) < 1 or abs(line - x1) < 1)
                       and (min(x1, hi) - max(x0, lo) if horizontal else min(y1, hi) - max(y0, lo)) > 1]
            centred = abs(op["offset"] - math.hypot(wx1 - wx0, wy1 - wy0) / 2) <= 1
            if len(sharing) == 2 and centred and op["type"] == "door":
                a, b = ids[sharing[0]], ids[sharing[1]]
                lines.append(f"  door between {a} and {b} at center width {op['width']:.0f} swing into {b}")
            else:
                lines.append(f"  # {op['id']} not mapped (off-centre, or not a door, on a partition)")
            continue
        for sid, (x0, y0, x1, y1, _) in boxes.items():
            half = wall["thickness"] / 2 + 1
            if horizontal and min(wx0, wx1) <= x0 and max(wx0, wx1) >= x1:
                edge = "bottom" if abs(wy0 - (y0 - wall["thickness"] / 2)) < half else (
                    "top" if abs(wy0 - (y1 + wall["thickness"] / 2)) < half else None)
                ux = 1 if wx1 > wx0 else -1
                centre = wx0 + ux * op["offset"]
                mid = (x0 + x1) / 2
            elif not horizontal and min(wy0, wy1) <= y0 and max(wy0, wy1) >= y1:
                edge = "left" if abs(wx0 - (x0 - wall["thickness"] / 2)) < half else (
                    "right" if abs(wx0 - (x1 + wall["thickness"] / 2)) < half else None)
                uy = 1 if wy1 > wy0 else -1
                centre = wy0 + uy * op["offset"]
                mid = (y0 + y1) / 2
            else:
                continue
            if edge is None or abs(centre - mid) > 1:
                continue            # only centred openings are mapped; others are left out
            kind = "door" if op["type"] == "door" else "window"
            extra = f" swing into {ids[sid]}" if kind == "door" else ""
            lines.append(f"  {kind} on {ids[sid]}.{edge} at center width {op['width']:.0f}{extra}")
            placed = True
            break
        if not placed:
            lines.append(f"  # {op['id']} not mapped (off-centre or shared wall)")
    lines.append("}")
    return "\n".join(lines) + "\n"


def archlang_crosscheck(model: dict, outdir: Path) -> dict[str, Any]:
    """Compile the model with ArchLang and compare its areas with ours."""
    source = archlang_source(model)
    if source is None:
        return {"ran": False, "reason": "model is outside the ArchLang adapter's coverage"}
    outdir.mkdir(parents=True, exist_ok=True)
    src = outdir / "plan.arch"
    src.write_text(source, encoding="utf-8")
    try:
        proc = _npx(_pinned("archlang"), ["compile", src.name, "-o", "plan-archlang.svg", "--json"], outdir)
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return {"ran": False, "reason": str(exc)}
    try:
        report = json.loads(proc.stdout)
    except json.JSONDecodeError:
        return {"ran": True, "ok": False, "reason": (proc.stderr or proc.stdout)[-300:]}
    ours = round(sum(polygon_area(s["polygon"]) for s in model["spaces"]) / 1e6, 2)
    theirs = round(sum(r.get("area_m2", 0) for r in report.get("summary", {}).get("rooms", [])), 2)
    return {"ran": True, "ok": bool(report.get("ok")) and abs(ours - theirs) < 0.01,
            "studio_area_m2": ours, "archlang_area_m2": theirs,
            "diagnostics": report.get("diagnostics", []),
            "files": ["plan.arch", "plan-archlang.svg"]}


def ifc_lite_crosscheck(ifc_path: Path) -> dict[str, Any]:
    """Ask ifc-lite (a separate IFC engine) whether it can cut every opening."""
    try:
        proc = _npx(_pinned("ifc-lite"), ["diagnose-geometry", ifc_path.name, "--json"], ifc_path.parent)
    except (FileNotFoundError, subprocess.TimeoutExpired) as exc:
        return {"ran": False, "reason": str(exc)}
    start = proc.stdout.find("{")
    try:
        report = json.loads(proc.stdout[start:])
    except (json.JSONDecodeError, ValueError):
        return {"ran": True, "ok": False, "reason": (proc.stderr or proc.stdout)[-300:]}
    return {"ran": True, "ok": report.get("totalCsgFailures", 1) == 0,
            "csg_failures": report.get("totalCsgFailures"),
            "hosts_with_openings": report.get("hostsWithOpenings"),
            "unsupported_items": report.get("totalUnsupportedItems")}


# ── ArchLang plan  →  canonical model ────────────────────────────────────────

def archlang_plan_json(source: Path) -> dict[str, Any]:
    """Compile a .arch file to ArchLang's Plan JSON (needs Node.js; downloads the CLI on first use)."""
    import tempfile

    from .common import StudioError
    with tempfile.TemporaryDirectory() as tmp:
        out = Path(tmp) / "plan.json"
        try:
            proc = _npx(_pinned("archlang"), ["compile", str(source.resolve()), "-o", str(out)], Path(tmp))
        except FileNotFoundError as exc:
            raise StudioError("Importing a .arch plan needs Node.js (npx).") from exc
        if not out.is_file():
            raise StudioError("ArchLang could not compile the plan:\n" + (proc.stderr or proc.stdout)[-800:])
        return json.loads(out.read_text(encoding="utf-8"))


def model_from_archlang(plan: dict[str, Any], *, height: float = 2700.0, source: str = "archlang") -> dict[str, Any]:
    """Turn ArchLang Plan JSON into the canonical building model.

    Covers plans made of axis-aligned rectangular rooms with walls derived from
    the rooms, which is ArchLang's recommended way to write a plan. Exterior
    walls are placed outside the room faces; where two rooms share an edge a
    partition is centred on it. Wall solids never overlap: at an outside corner
    the east-west wall runs through, at an inside corner the north-south wall
    stops short. Geometry is marked `designed`: it is a proposal, not a survey.
    """
    from .common import StudioError
    from .geometry.model import empty_model, provenance

    rooms = plan.get("rooms") or []
    if not rooms:
        raise StudioError("The ArchLang plan has no rooms.")
    if plan.get("units", "mm") != "mm":
        raise StudioError("Only millimetre ArchLang plans are supported.")
    if plan.get("walls"):
        raise StudioError("This importer handles plans whose walls are derived from rooms "
                          "(`walls from rooms`); this plan also draws walls by hand.")
    spec = plan.get("walls_from_rooms") or {}
    t_ext, t_part = float(spec.get("exterior", 200)), float(spec.get("partition", 100))
    for r in rooms:
        if len(r.get("floor_polygon", [])) != 4:
            raise StudioError(f"Room {r.get('id')} is not a rectangle; only rectangular rooms are supported.")
    top = max(r["y"] + r["height"] for r in rooms)
    rects = [(float(r["x"]), top - float(r["y"] + r["height"]), float(r["x"] + r["width"]), top - float(r["y"]), r)
             for r in rooms]

    def inside(x: float, y: float) -> bool:
        return any(x0 < x < x1 and y0 < y < y1 for x0, y0, x1, y1, _ in rects)

    # Every room edge: (orientation, line coordinate, outward sign, from, to).
    edges = []
    for x0, y0, x1, y1, _ in rects:
        edges += [("h", y0, -1, x0, x1), ("h", y1, 1, x0, x1), ("v", x0, -1, y0, y1), ("v", x1, 1, y0, y1)]
    exterior: dict[tuple, list[list[float]]] = {}
    partitions: set[tuple] = set()
    for i, (o, c, sgn, a, b) in enumerate(edges):
        shared = sorted((max(a, a2), min(b, b2)) for j, (o2, c2, s2, a2, b2) in enumerate(edges)
                        if j != i and o2 == o and abs(c2 - c) < 1e-6 and s2 == -sgn and min(b, b2) - max(a, a2) > 1e-6)
        cursor = a
        for s0, s1 in shared:
            if s0 - cursor > 1e-6:
                exterior.setdefault((o, c, sgn), []).append([cursor, s0])
            partitions.add((o, c, round(s0, 3), round(s1, 3)))
            cursor = max(cursor, s1)
        if b - cursor > 1e-6:
            exterior.setdefault((o, c, sgn), []).append([cursor, b])

    model = empty_model(plan.get("plan") or "Plan")
    model["levels"].append({"id": "L00", "name": "Ground floor", "elevation": 0.0, "height": float(height)})
    prov = provenance("designed", source, 1.0, "From an ArchLang plan. Wall height is not in the plan: set by the importer.")
    walls: list[dict[str, Any]] = []
    eps = 1.0

    def add_wall(start, end, thickness, external):
        walls.append({"id": f"W-{len(walls) + 1:03d}", "name": "External wall" if external else "Partition",
                      "level": "L00", "start": [round(start[0], 3), round(start[1], 3)],
                      "end": [round(end[0], 3), round(end[1], 3)], "thickness": thickness,
                      "height": float(height), "external": external, "provenance": prov})

    for (o, c, sgn), pieces in sorted(exterior.items()):
        pieces.sort()
        merged = [pieces[0][:]]
        for a, b in pieces[1:]:
            if a - merged[-1][1] < 1e-6:
                merged[-1][1] = max(merged[-1][1], b)
            else:
                merged.append([a, b])
        for a, b in merged:
            lo, hi = a, b
            for end, d in ((a, -1), (b, 1)):
                # Look just past this end of the edge, on the outside and on the inside of the line.
                beyond_out = inside(end + d * eps, c + sgn * eps) if o == "h" else inside(c + sgn * eps, end + d * eps)
                beyond_in = inside(end + d * eps, c - sgn * eps) if o == "h" else inside(c - sgn * eps, end + d * eps)
                convex, reflex = (not beyond_out and not beyond_in), beyond_out
                if o == "h" and convex:
                    lo, hi = (lo - t_ext, hi) if d < 0 else (lo, hi + t_ext)     # runs through the outside corner
                if o == "v" and reflex:
                    lo, hi = (lo + t_ext, hi) if d < 0 else (lo, hi - t_ext)     # stops short at an inside corner
            centre = c + sgn * t_ext / 2
            if hi - lo > 1e-6:
                add_wall((lo, centre) if o == "h" else (centre, lo), (hi, centre) if o == "h" else (centre, hi), t_ext, True)
    for o, c, a, b in sorted(partitions):
        add_wall((a, c) if o == "h" else (c, a), (b, c) if o == "h" else (c, b), t_part, False)
    model["walls"] = walls

    for n, (x0, y0, x1, y1, r) in enumerate(rects, 1):
        uses = r.get("uses") or []
        model["spaces"].append({"id": f"SP-{n:03d}", "name": r.get("label") or r.get("id") or f"Room {n}",
                                "level": "L00", "function": uses[0] if uses else "", "source_id": r.get("id", ""),
                                "polygon": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], "provenance": prov})
        model["slabs"].append({"id": f"SL-{n:03d}", "name": f"Floor, {r.get('label') or r.get('id')}", "level": "L00",
                               "polygon": [[x0, y0], [x1, y0], [x1, y1], [x0, y1]], "thickness": 200.0,
                               "provenance": prov})

    import math
    counts = {"door": 0, "window": 0}
    for op in plan.get("openings") or []:
        kind = "door" if op.get("kind") == "door" else ("window" if op.get("kind") == "window" else None)
        if kind is None:
            continue                                  # cased openings are not modelled yet
        px, py = float(op["x"]), top - float(op["y"])
        best = None
        for w in walls:
            (sx, sy), (ex, ey) = w["start"], w["end"]
            length = math.hypot(ex - sx, ey - sy)
            ux, uy = (ex - sx) / length, (ey - sy) / length
            along = (px - sx) * ux + (py - sy) * uy
            across = abs(-(px - sx) * uy + (py - sy) * ux)
            if -1e-6 <= along <= length + 1e-6 and across <= w["thickness"] / 2 + 1 and (best is None or across < best[0]):
                best = (across, w, along)
        if best is None:
            raise StudioError(f"Opening {op.get('id')} does not sit on any wall of the plan.")
        counts[kind] += 1
        sill = float(op.get("sill", 0 if kind == "door" else 900))
        head = float(op.get("head", 2100))
        model["openings"].append({"id": f"{'D' if kind == 'door' else 'WN'}-{counts[kind]:03d}", "type": kind,
                                  "wall": best[1]["id"], "offset": round(best[2], 3), "width": float(op["width"]),
                                  "height": head - sill, "sill": sill, "source_id": op.get("id", ""),
                                  "provenance": prov})
    return model


# ── Canonical model  →  Pascal scene (headless, over Pascal's own MCP server) ─

def pascal_push(model: dict, out_json: Path, timeout: float = 420) -> dict[str, Any]:
    """Build the model in Pascal through its local MCP server and read it back.

    Pascal runs headless (no editor window, no account). Walls, doors and
    windows are created with Pascal's own tools in one server session; the
    scene is then exported as Pascal JSON so it can be opened in the Pascal
    editor, and the walls are read back and compared with the model. Pascal
    works in metres with +Z towards the viewer, so north (+Y here) becomes -Z.
    """
    import shutil

    from .common import StudioError
    if not shutil.which("npx"):
        raise StudioError("Exporting to Pascal needs Node.js (npx).")
    try:
        return _pascal_build(model, out_json, timeout)
    except StudioError:
        raise
    except BaseException as exc:
        if isinstance(exc, (KeyboardInterrupt, SystemExit)):
            raise
        raise StudioError(f"Pascal's MCP server failed: {type(exc).__name__}: {str(exc)[:200]}") from exc


def _pascal_build(model: dict, out_json: Path, timeout: float) -> dict[str, Any]:
    import asyncio
    import os

    from . import secrets
    from .geometry.model import wall_length

    entry = integration("pascal-editor")
    env = secrets.child_env(entry.get("secrets", []))

    async def run() -> dict[str, Any]:
        from mcp import ClientSession, StdioServerParameters
        from mcp.client.stdio import stdio_client
        params = StdioServerParameters(command=entry["mcp"]["command"], args=list(entry["mcp"]["args"]), env=env)
        with open(os.devnull, "w") as quiet:
            async with stdio_client(params, errlog=quiet) as (read, write):
                async with ClientSession(read, write) as client:
                    await client.initialize()

                    async def call(tool: str, arguments: dict) -> tuple[bool, Any, str]:
                        res = await asyncio.wait_for(client.call_tool(tool, arguments), 120)
                        text = " ".join(getattr(p, "text", "") or "" for p in res.content)
                        try:
                            data = json.loads(text)
                        except (json.JSONDecodeError, TypeError):
                            data = None
                        ok = not getattr(res, "is_error", False) and not (isinstance(data, dict) and data.get("ok") is False)
                        return ok, data, text

                    await call("clear_scene", {"reason": "Studio export: rebuild the scene from the canonical model"})
                    wall_ids: dict[str, str] = {}
                    problems: list[str] = []
                    for w in model["walls"]:
                        ok, data, text = await call("add_wall", {
                            "start": [w["start"][0] / 1000, -w["start"][1] / 1000],
                            "end": [w["end"][0] / 1000, -w["end"][1] / 1000],
                            "thickness": w["thickness"] / 1000, "height": w["height"] / 1000})
                        if ok and data and data.get("wallId"):
                            wall_ids[w["id"]] = data["wallId"]
                        else:
                            problems.append(f"{w['id']}: {text[:160]}")
                    walls = {w["id"]: w for w in model["walls"]}
                    placed = 0
                    for op in model.get("openings", []):
                        host = walls[op["wall"]]
                        if op["wall"] not in wall_ids:
                            continue
                        arguments = {"wallId": wall_ids[op["wall"]], "t": op["offset"] / wall_length(host),
                                     "width": op["width"] / 1000, "height": op["height"] / 1000}
                        if op["type"] == "window":
                            arguments["sillHeight"] = op.get("sill", 0) / 1000
                        ok, data, text = await call("add_door" if op["type"] == "door" else "add_window", arguments)
                        if ok:
                            placed += 1
                        else:
                            problems.append(f"{op['id']}: {text[:160]}")
                    _, got, _ = await call("get_walls", {})
                    _, _, scene = await call("export_json", {"pretty": True})
                    return {"wall_ids": wall_ids, "placed": placed, "problems": problems,
                            "walls_back": (got or {}).get("walls", []), "scene": scene}

    result = asyncio.run(asyncio.wait_for(run(), timeout))
    lengths_model = sorted(round(wall_length(w) / 1000, 3) for w in model["walls"])
    lengths_back = sorted(round(float(w.get("length", 0)), 3) for w in result["walls_back"])
    openings_back = sum(len(w.get("openings", [])) for w in result["walls_back"])
    out_json.parent.mkdir(parents=True, exist_ok=True)
    out_json.write_text(result["scene"], encoding="utf-8")
    report = {
        "ok": not result["problems"] and lengths_model == lengths_back
              and openings_back == len(model.get("openings", [])),
        "walls_sent": len(model["walls"]), "walls_in_pascal": len(result["walls_back"]),
        "wall_lengths_m_model": lengths_model, "wall_lengths_m_pascal": lengths_back,
        "openings_sent": len(model.get("openings", [])), "openings_in_pascal": openings_back,
        "problems": result["problems"], "scene_file": str(out_json), "pascal_cli": _pinned("pascal-editor"),
    }
    return report
