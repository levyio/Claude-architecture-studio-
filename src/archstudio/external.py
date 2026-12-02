"""Optional cross-checks with third-party command-line tools.

These run only when the user has switched the tool on (`studio tools enable
archlang ifc-lite`), because `npx` downloads the package from the npm
registry on first use. Versions are pinned in the integration registry.
Everything here is an independent second opinion on files the studio already
produced; nothing depends on it.
"""
from __future__ import annotations

import json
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
    return subprocess.run([npx, "-y", package, *args], cwd=str(cwd), capture_output=True,
                          text=True, timeout=timeout)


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
