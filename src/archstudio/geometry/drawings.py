"""Dimensioned plan drawings from the canonical model: SVG sheet and DXF.

SVG: a real sheet (A3 landscape by default) drawn at a stated scale with a
title block, so it prints true to scale.
DXF: model space in millimetres on AIA-style layers, with real DIMENSION
entities, read back and audited after writing.
"""
from __future__ import annotations

import math
from html import escape
from pathlib import Path

from ..common import StudioError
from .model import (bounds, model_facts, opening_outline, polygon_area, polygon_centroid,
                    wall_axes, wall_outline)

SHEETS = {"A4": (297, 210), "A3": (420, 297), "A2": (594, 420), "A1": (841, 594)}
SCALES = [20, 25, 50, 100, 200, 500]
MARGIN = 10          # sheet mm
TITLE_H = 28         # sheet mm
DIM_GAP = 700        # model mm, first dimension chain outside the building


def _pick_scale(model_w: float, model_h: float, sheet: tuple[float, float]) -> int:
    avail_w = sheet[0] - 2 * MARGIN - 30
    avail_h = sheet[1] - 2 * MARGIN - TITLE_H - 30
    for scale in SCALES:
        if (model_w + 4 * DIM_GAP) / scale <= avail_w and (model_h + 4 * DIM_GAP) / scale <= avail_h:
            return scale
    return SCALES[-1]


def _interior_side(model: dict, wall: dict) -> int:
    """+1 if the wall's left-hand normal points into a space, else -1."""
    (_, _), (nx, ny) = wall_axes(wall)
    mx = (wall["start"][0] + wall["end"][0]) / 2
    my = (wall["start"][1] + wall["end"][1]) / 2
    best, best_d = 1, float("inf")
    for space in model.get("spaces", []):
        cx, cy = polygon_centroid(space["polygon"])
        d = math.hypot(cx - mx, cy - my)
        if d < best_d:
            best_d = d
            best = 1 if (cx - mx) * nx + (cy - my) * ny >= 0 else -1
    return best


def _axis_aligned_box(polygon: list) -> tuple[float, float, float, float] | None:
    """(x0, y0, x1, y1) when the polygon is a rectangle parallel to the axes, else None.

    Clear dimensions are only drawn for these: a bounding box is not a room size
    for a rotated or irregular room, and a wrong dimension is worse than none.
    """
    xs = sorted({round(p[0], 3) for p in polygon})
    ys = sorted({round(p[1], 3) for p in polygon})
    if len(polygon) == 4 and len(xs) == 2 and len(ys) == 2:
        return xs[0], ys[0], xs[1], ys[1]
    return None


def plan_svg(model: dict, out: Path, *, title: str = "Ground floor plan",
             project_name: str = "", drawing_no: str = "A-100", revision: str = "P01",
             status: str = "WIP", sheet: str = "A3", true_north_deg: float = 0.0) -> dict:
    sheet_w, sheet_h = SHEETS[sheet]
    x0, y0, x1, y1 = bounds(model)
    mw, mh = x1 - x0, y1 - y0
    scale = _pick_scale(mw, mh, (sheet_w, sheet_h))
    area_w = sheet_w - 2 * MARGIN
    area_h = sheet_h - 2 * MARGIN - TITLE_H
    ox = MARGIN + (area_w - mw / scale) / 2
    oy = MARGIN + (area_h - mh / scale) / 2

    def P(x: float, y: float) -> tuple[float, float]:
        return ox + (x - x0) / scale, oy + (y1 - y) / scale

    def pts(poly) -> str:
        return " ".join(f"{a:.2f},{b:.2f}" for a, b in (P(x, y) for x, y in poly))

    facts = model_facts(model)
    walls = {w["id"]: w for w in model["walls"]}
    s: list[str] = []
    s.append(f'<svg xmlns="http://www.w3.org/2000/svg" width="{sheet_w}mm" height="{sheet_h}mm" '
             f'viewBox="0 0 {sheet_w} {sheet_h}" font-family="Helvetica, Arial, sans-serif">')
    s.append(f'<title>{escape(title)} — {escape(project_name)}</title>')
    s.append(f'<rect width="{sheet_w}" height="{sheet_h}" fill="#ffffff"/>')
    s.append(f'<rect x="{MARGIN}" y="{MARGIN}" width="{area_w}" height="{sheet_h - 2 * MARGIN}" '
             'fill="none" stroke="#111" stroke-width="0.5"/>')

    # Spaces: light fill, name, clear size and area.
    s.append('<g id="spaces">')
    for sp in model["spaces"]:
        s.append(f'<polygon points="{pts(sp["polygon"])}" fill="#f6f4ee" stroke="none"/>')
    s.append('</g>')

    # Walls: solid poché.
    s.append('<g id="walls" fill="#2b2b2b" stroke="#111" stroke-width="0.18">')
    for w in model["walls"]:
        s.append(f'<polygon data-id="{escape(w["id"])}" points="{pts(wall_outline(w))}"/>')
    s.append('</g>')

    # Openings.
    s.append('<g id="openings" stroke="#111" stroke-width="0.18" fill="none">')
    for op in model["openings"]:
        w = walls[op["wall"]]
        quad = opening_outline(w, op)
        s.append(f'<polygon points="{pts(quad)}" fill="#ffffff" stroke="none"/>')
        (ux, uy), (nx, ny) = wall_axes(w)
        sx, sy = w["start"]
        a = op["offset"] - op["width"] / 2
        b = op["offset"] + op["width"] / 2
        pa = (sx + ux * a, sy + uy * a)
        pb = (sx + ux * b, sy + uy * b)
        if op["type"] == "window":
            for k in (-0.25, 0.25):
                o = w["thickness"] * k
                p1, p2 = P(pa[0] + nx * o, pa[1] + ny * o), P(pb[0] + nx * o, pb[1] + ny * o)
                s.append(f'<line x1="{p1[0]:.2f}" y1="{p1[1]:.2f}" x2="{p2[0]:.2f}" y2="{p2[1]:.2f}"/>')
            for p in (pa, pb):
                h = w["thickness"] / 2
                p1, p2 = P(p[0] + nx * h, p[1] + ny * h), P(p[0] - nx * h, p[1] - ny * h)
                s.append(f'<line x1="{p1[0]:.2f}" y1="{p1[1]:.2f}" x2="{p2[0]:.2f}" y2="{p2[1]:.2f}"/>')
        else:
            side = _interior_side(model, w)
            h = w["thickness"] / 2 * side
            hinge = (pa[0] + nx * h, pa[1] + ny * h)
            leaf_end = (hinge[0] + nx * side * op["width"], hinge[1] + ny * side * op["width"])
            closed = (pb[0] + nx * h, pb[1] + ny * h)
            ph, pl, pc = P(*hinge), P(*leaf_end), P(*closed)
            r = op["width"] / scale
            # Sweep direction follows the turn from the open leaf to the closed position.
            cross = (pl[0] - ph[0]) * (pc[1] - ph[1]) - (pl[1] - ph[1]) * (pc[0] - ph[0])
            sweep = 1 if cross > 0 else 0
            s.append(f'<line x1="{ph[0]:.2f}" y1="{ph[1]:.2f}" x2="{pl[0]:.2f}" y2="{pl[1]:.2f}" stroke-width="0.35"/>')
            s.append(f'<path d="M {pl[0]:.2f} {pl[1]:.2f} A {r:.2f} {r:.2f} 0 0 {sweep} {pc[0]:.2f} {pc[1]:.2f}" '
                     'stroke-dasharray="0.8 0.6"/>')
        mid = P((pa[0] + pb[0]) / 2 - nx * (w["thickness"] / 2 + 260) * _interior_side(model, w),
                (pa[1] + pb[1]) / 2 - ny * (w["thickness"] / 2 + 260) * _interior_side(model, w))
        s.append(f'<text x="{mid[0]:.2f}" y="{mid[1] + 0.8:.2f}" font-size="2.2" text-anchor="middle" '
                 f'fill="#111" stroke="none">{escape(op["id"])}</text>')
    s.append('</g>')

    # Room labels.
    s.append('<g id="labels" fill="#111">')
    for sp in model["spaces"]:
        cx, cy = P(*polygon_centroid(sp["polygon"]))
        box = _axis_aligned_box(sp["polygon"])
        area = polygon_area(sp["polygon"]) / 1e6
        s.append(f'<text x="{cx:.2f}" y="{cy - 2.5:.2f}" font-size="3.5" font-weight="bold" '
                 f'text-anchor="middle">{escape(sp["name"])}</text>')
        line_y = cy + 1.8
        if box:
            s.append(f'<text x="{cx:.2f}" y="{line_y:.2f}" font-size="2.5" text-anchor="middle">'
                     f'{box[2] - box[0]:.0f} × {box[3] - box[1]:.0f}</text>')
            line_y += 3.6
        s.append(f'<text x="{cx:.2f}" y="{line_y:.2f}" font-size="2.5" text-anchor="middle">'
                 f'{area:.2f} m² · {escape(sp["id"])}</text>')
    s.append('</g>')

    # Overall external dimensions (bottom and right).
    def dim(p1, p2, offset_vec, text):
        a = P(p1[0] + offset_vec[0], p1[1] + offset_vec[1])
        b = P(p2[0] + offset_vec[0], p2[1] + offset_vec[1])
        e1, e2 = P(*p1), P(*p2)
        out_ = [f'<line x1="{e1[0]:.2f}" y1="{e1[1]:.2f}" x2="{a[0]:.2f}" y2="{a[1]:.2f}" stroke-width="0.1"/>',
                f'<line x1="{e2[0]:.2f}" y1="{e2[1]:.2f}" x2="{b[0]:.2f}" y2="{b[1]:.2f}" stroke-width="0.1"/>',
                f'<line x1="{a[0]:.2f}" y1="{a[1]:.2f}" x2="{b[0]:.2f}" y2="{b[1]:.2f}" stroke-width="0.18"/>']
        for q in (a, b):
            out_.append(f'<line x1="{q[0] - 0.9:.2f}" y1="{q[1] + 0.9:.2f}" x2="{q[0] + 0.9:.2f}" '
                        f'y2="{q[1] - 0.9:.2f}" stroke-width="0.3"/>')
        mx, my = (a[0] + b[0]) / 2, (a[1] + b[1]) / 2
        if abs(a[0] - b[0]) < 1e-6:
            out_.append(f'<text x="{mx + 1.2:.2f}" y="{my:.2f}" font-size="2.5" text-anchor="middle" '
                        f'transform="rotate(-90 {mx + 1.2:.2f} {my:.2f})" stroke="none" fill="#111">{text}</text>')
        else:
            out_.append(f'<text x="{mx:.2f}" y="{my - 1.0:.2f}" font-size="2.5" text-anchor="middle" '
                        f'stroke="none" fill="#111">{text}</text>')
        return out_

    s.append('<g id="dimensions" stroke="#111" fill="none">')
    s += dim((x0, y0), (x1, y0), (0, -DIM_GAP), f"{mw:.0f}")
    s += dim((x1, y0), (x1, y1), (DIM_GAP, 0), f"{mh:.0f}")
    for sp in model["spaces"]:
        box = _axis_aligned_box(sp["polygon"])
        if box:
            bx0, by0, bx1, by1 = box
            # Width chain sits near the top of the room, clear of door swings.
            s += dim((bx0, by1), (bx1, by1), (0, -450), f"{bx1 - bx0:.0f}")
            s += dim((bx0, by0), (bx0, by1), (350, 0), f"{by1 - by0:.0f}")
    s.append('</g>')

    # North arrow and scale bar.
    nx_, ny_ = sheet_w - MARGIN - 14, MARGIN + 16
    s.append(f'<g id="north" stroke="#111" fill="#111" transform="rotate({float(true_north_deg):.2f} {nx_} {ny_})"><line x1="{nx_}" y1="{ny_ + 7}" x2="{nx_}" y2="{ny_ - 7}" stroke-width="0.3"/>'
             f'<polygon points="{nx_},{ny_ - 9} {nx_ - 2},{ny_ - 4} {nx_ + 2},{ny_ - 4}"/>'
             f'<text x="{nx_}" y="{ny_ - 10.5}" font-size="3" text-anchor="middle" stroke="none">N</text></g>')
    bar_m = 1 if scale <= 50 else (5 if scale <= 200 else 10)
    bx, by = MARGIN + 6, sheet_h - MARGIN - TITLE_H - 6
    seg = bar_m * 1000 / scale
    s.append(f'<g id="scalebar" stroke="#111" stroke-width="0.2"><rect x="{bx}" y="{by}" width="{seg}" height="1.2" fill="#111"/>'
             f'<rect x="{bx + seg}" y="{by}" width="{seg}" height="1.2" fill="#fff"/>'
             f'<text x="{bx}" y="{by - 1}" font-size="2.2" stroke="none">0</text>'
             f'<text x="{bx + seg}" y="{by - 1}" font-size="2.2" text-anchor="middle" stroke="none">{bar_m} m</text>'
             f'<text x="{bx + 2 * seg}" y="{by - 1}" font-size="2.2" text-anchor="middle" stroke="none">{2 * bar_m} m</text></g>')

    # Title block.
    ty = sheet_h - MARGIN - TITLE_H
    s.append(f'<g id="titleblock" stroke="#111" stroke-width="0.35" fill="none">'
             f'<line x1="{MARGIN}" y1="{ty}" x2="{sheet_w - MARGIN}" y2="{ty}"/>'
             f'<line x1="{sheet_w - MARGIN - 150}" y1="{ty}" x2="{sheet_w - MARGIN - 150}" y2="{sheet_h - MARGIN}"/>'
             f'<line x1="{sheet_w - MARGIN - 60}" y1="{ty}" x2="{sheet_w - MARGIN - 60}" y2="{sheet_h - MARGIN}"/></g>')
    reliable = facts["dimensionally_reliable"]
    counts = ", ".join(f"{v} {k}" for k, v in sorted(facts["provenance_counts"].items()))
    note = ("Geometry status: " + counts + ". " +
            ("Dimensions are from measured, approved, designed or synthetic sources."
             if reliable else
             "CONTAINS INFERRED GEOMETRY — dimensions are estimates, do not scale or build from this drawing."))
    note_attrs = "" if reliable else 'fill="#b00020" font-weight="bold"'
    s.append(f'<g id="titletext" fill="#111">'
             f'<text x="{MARGIN + 4}" y="{ty + 7}" font-size="2.4">NOTES</text>'
             f'<text x="{MARGIN + 4}" y="{ty + 12}" font-size="2.4">All dimensions in millimetres. Areas are net internal.</text>'
             f'<text x="{MARGIN + 4}" y="{ty + 16.5}" font-size="2.4" {note_attrs}>{escape(note)}</text>'
             f'<text x="{MARGIN + 4}" y="{ty + 21}" font-size="2.4">Not for construction. Architectural, structural and regulatory compliance requires professional review.</text>'
             f'<text x="{sheet_w - MARGIN - 146}" y="{ty + 7}" font-size="2.4">PROJECT</text>'
             f'<text x="{sheet_w - MARGIN - 146}" y="{ty + 13}" font-size="4" font-weight="bold">{escape(project_name or model.get("name", ""))}</text>'
             f'<text x="{sheet_w - MARGIN - 146}" y="{ty + 19}" font-size="2.4">DRAWING</text>'
             f'<text x="{sheet_w - MARGIN - 146}" y="{ty + 24.5}" font-size="3.4">{escape(title)}</text>'
             f'<text x="{sheet_w - MARGIN - 56}" y="{ty + 7}" font-size="2.4">NO.</text>'
             f'<text x="{sheet_w - MARGIN - 44}" y="{ty + 7}" font-size="3.4" font-weight="bold">{escape(drawing_no)}</text>'
             f'<text x="{sheet_w - MARGIN - 56}" y="{ty + 13}" font-size="2.4">SCALE</text>'
             f'<text x="{sheet_w - MARGIN - 44}" y="{ty + 13}" font-size="3">1:{scale} @ {sheet}</text>'
             f'<text x="{sheet_w - MARGIN - 56}" y="{ty + 19}" font-size="2.4">REV</text>'
             f'<text x="{sheet_w - MARGIN - 44}" y="{ty + 19}" font-size="3">{escape(revision)}</text>'
             f'<text x="{sheet_w - MARGIN - 56}" y="{ty + 25}" font-size="2.4">STATUS</text>'
             f'<text x="{sheet_w - MARGIN - 44}" y="{ty + 25}" font-size="3">{escape(status)}</text></g>')
    s.append('</svg>')
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(s), encoding="utf-8")
    return {"path": str(out), "scale": f"1:{scale}", "sheet": sheet,
            "external_width_mm": mw, "external_depth_mm": mh}


LAYERS = {
    "A-WALL": 7, "A-DOOR": 3, "A-GLAZ": 4, "A-FLOR-OTLN": 8, "A-AREA-IDEN": 2,
    "A-ANNO-DIMS": 1, "A-ANNO-TEXT": 7,
}


def plan_dxf(model: dict, out: Path, *, title: str = "Ground floor plan") -> dict:
    try:
        import ezdxf
        from ezdxf import units
    except ImportError as exc:  # pragma: no cover - dependency is in the default install
        raise StudioError("DXF export needs the 'ezdxf' package.") from exc

    doc = ezdxf.new("R2018", setup=True)
    doc.units = units.MM
    doc.header["$MEASUREMENT"] = 1
    for name, color in LAYERS.items():
        doc.layers.add(name, color=color)
    doc.appids.add("ARCHSTUDIO")
    msp = doc.modelspace()
    walls = {w["id"]: w for w in model["walls"]}

    for sp in model["spaces"]:
        outline = msp.add_lwpolyline(sp["polygon"], close=True, dxfattribs={"layer": "A-FLOR-OTLN"})
        outline.set_xdata("ARCHSTUDIO", [(1000, sp["id"]), (1000, sp["provenance"]["status"])])
        cx, cy = polygon_centroid(sp["polygon"])
        area = polygon_area(sp["polygon"]) / 1e6
        msp.add_text(f"{sp['name']} ({sp['id']})", height=150,
                     dxfattribs={"layer": "A-AREA-IDEN"}).set_placement(
            (cx, cy + 120), align=ezdxf.enums.TextEntityAlignment.MIDDLE_CENTER)
        msp.add_text(f"{area:.2f} m2", height=120,
                     dxfattribs={"layer": "A-AREA-IDEN"}).set_placement(
            (cx, cy - 140), align=ezdxf.enums.TextEntityAlignment.MIDDLE_CENTER)
    for w in model["walls"]:
        pl = msp.add_lwpolyline(wall_outline(w), close=True, dxfattribs={"layer": "A-WALL"})
        # Stable id and provenance travel with the entity as extended data.
        pl.set_xdata("ARCHSTUDIO", [(1000, w["id"]), (1000, w["provenance"]["status"])])
    for op in model["openings"]:
        layer = "A-DOOR" if op["type"] == "door" else "A-GLAZ"
        box = msp.add_lwpolyline(opening_outline(walls[op["wall"]], op), close=True,
                                 dxfattribs={"layer": layer})
        box.set_xdata("ARCHSTUDIO", [(1000, op["id"]), (1000, op["provenance"]["status"])])

    x0, y0, x1, y1 = bounds(model)
    dimstyle = "EZ_MM_1_H25_CM" if "EZ_MM_1_H25_CM" in doc.dimstyles else "Standard"
    override = {"dimtxt": 120, "dimasz": 100, "dimexe": 60, "dimexo": 60, "dimgap": 40,
                "dimlfac": 1, "dimdec": 0}
    dims = [((x0, y0), (x1, y0), (x0, y0 - DIM_GAP), 0),
            ((x1, y0), (x1, y1), (x1 + DIM_GAP, y0), 90)]
    for sp in model["spaces"]:
        box = _axis_aligned_box(sp["polygon"])
        if box:
            bx0, by0, bx1, by1 = box
            dims.append(((bx0, by1), (bx1, by1), (bx0, by1 - 450), 0))
            dims.append(((bx0, by0), (bx0, by1), (bx0 + 350, by0), 90))
    for p1, p2, base, angle in dims:
        d = msp.add_linear_dim(base=base, p1=p1, p2=p2, angle=angle, dimstyle=dimstyle,
                               override=override, dxfattribs={"layer": "A-ANNO-DIMS"})
        d.render()
    msp.add_text(title, height=200, dxfattribs={"layer": "A-ANNO-TEXT"}).set_placement(
        (x0, y0 - DIM_GAP - 600))
    out.parent.mkdir(parents=True, exist_ok=True)
    doc.saveas(out)
    return check_dxf(out)


def check_dxf(path: Path) -> dict:
    """Read the DXF back, run the ezdxf auditor and report what is in it."""
    import ezdxf
    from ezdxf import bbox
    doc = ezdxf.readfile(path)
    auditor = doc.audit()
    msp = doc.modelspace()
    wall_polys = [e for e in msp.query('LWPOLYLINE[layer=="A-WALL"]')]
    ext = bbox.extents(wall_polys) if wall_polys else None
    return {
        "path": str(path),
        "dxf_version": doc.dxfversion,
        "units": "mm" if doc.units == 4 else str(doc.units),
        "audit_errors": len(auditor.errors),
        "walls": len(wall_polys),
        "doors": len(msp.query('LWPOLYLINE[layer=="A-DOOR"]')),
        "windows": len(msp.query('LWPOLYLINE[layer=="A-GLAZ"]')),
        "dimensions": len(msp.query("DIMENSION")),
        "dimension_values": sorted(round(d.get_measurement(), 1) for d in msp.query("DIMENSION")),
        "wall_extent_mm": [round(ext.size.x, 1), round(ext.size.y, 1)] if ext else None,
        "layers": sorted(l.dxf.name for l in doc.layers if l.dxf.name.startswith("A-")),
        "stable_ids": sorted(e.get_xdata("ARCHSTUDIO")[0].value for e in msp.query("LWPOLYLINE")
                             if e.has_xdata("ARCHSTUDIO")),
    }


def wall_bearing(model: dict, wall: dict, true_north_deg: float = 0.0) -> float:
    """Compass bearing (degrees clockwise from true north) the wall's outside face looks at."""
    (_, _), (nx, ny) = wall_axes(wall)
    side = _interior_side(model, wall)
    ox, oy = -nx * side, -ny * side          # outward normal in model axes (+Y = drawing north)
    bearing = math.degrees(math.atan2(ox, oy)) % 360
    return (bearing - true_north_deg) % 360


def compass(bearing: float) -> str:
    return ["N", "NE", "E", "SE", "S", "SW", "W", "NW"][int(((bearing + 22.5) % 360) // 45)]


def elevations_svg(model: dict, out: Path, *, project_name: str = "", drawing_no: str = "A-200",
                   revision: str = "P01", status: str = "WIP", sheet: str = "A3") -> dict:
    """Four orthographic elevations of the external walls, one per drawing side."""
    sheet_w, sheet_h = SHEETS[sheet]
    # A wall appears in every view its outside face is turned towards, so a diagonal wall
    # is drawn (foreshortened) in two views instead of being dropped.
    look = {"South": (0.0, -1.0), "East": (1.0, 0.0), "North": (0.0, 1.0), "West": (-1.0, 0.0)}
    views: dict[str, list] = {name: [] for name in look}       # walls facing the viewer
    edge_on: dict[str, list] = {name: [] for name in look}     # walls seen end-on (their thickness shows)
    for wall in model["walls"]:
        if not wall.get("external"):
            continue
        (_, _), (nx, ny) = wall_axes(wall)
        side = _interior_side(model, wall)
        ox, oy = -nx * side, -ny * side
        for name, (dx, dy) in look.items():
            facing = ox * dx + oy * dy
            if facing > 0.17:                     # turned towards the viewer by more than about 10 degrees
                views[name].append(wall)
            elif facing > -0.17:
                edge_on[name].append(wall)
    openings: dict[str, list] = {}
    for op in model["openings"]:
        openings.setdefault(op["wall"], []).append(op)
    x0, y0, x1, y1 = bounds(model)
    span = max(x1 - x0, y1 - y0)
    top = max(w["height"] for w in model["walls"])
    cell_w = (sheet_w - 2 * MARGIN) / 2
    cell_h = (sheet_h - 2 * MARGIN - TITLE_H) / 2
    scale = next((sc for sc in SCALES if span / sc <= cell_w - 30 and top / sc <= cell_h - 30), SCALES[-1])
    s = [f'<svg xmlns="http://www.w3.org/2000/svg" width="{sheet_w}mm" height="{sheet_h}mm" '
         f'viewBox="0 0 {sheet_w} {sheet_h}" font-family="Helvetica, Arial, sans-serif">',
         f'<title>Elevations — {escape(project_name)}</title>',
         f'<rect width="{sheet_w}" height="{sheet_h}" fill="#fff"/>',
         f'<rect x="{MARGIN}" y="{MARGIN}" width="{sheet_w - 2 * MARGIN}" height="{sheet_h - 2 * MARGIN}" '
         'fill="none" stroke="#111" stroke-width="0.5"/>']
    for i, (name, walls_) in enumerate(views.items()):
        col, row = i % 2, i // 2
        cx = MARGIN + cell_w * col + cell_w / 2
        base = MARGIN + cell_h * row + cell_h - 16
        horizontal = name in ("South", "North")
        # Looking at the south face you see east on the right; at the north face, west on the right.
        flip = name in ("North", "East")
        lo, hi = (x0, x1) if horizontal else (y0, y1)
        width = hi - lo

        def X(v: float) -> float:
            u = (hi - v) if flip else (v - lo)
            return cx - width / scale / 2 + u / scale

        s.append(f'<g id="elevation-{name.lower()}" stroke="#111" fill="none" stroke-width="0.25">')
        s.append(f'<line x1="{cx - cell_w / 2 + 8:.2f}" y1="{base:.2f}" x2="{cx + cell_w / 2 - 8:.2f}" y2="{base:.2f}" stroke-width="0.5"/>')
        axis = 0 if horizontal else 1
        for wall in edge_on[name]:
            xs_ = [X(corner[axis]) for corner in wall_outline(wall)]
            s.append(f'<rect x="{min(xs_):.2f}" y="{base - wall["height"] / scale:.2f}" width="{max(xs_) - min(xs_):.2f}" '
                     f'height="{wall["height"] / scale:.2f}" fill="#f1efe9"/>')
        for wall in walls_:
            xs_ = [X(corner[axis]) for corner in wall_outline(wall)]
            left, right = min(xs_), max(xs_)
            s.append(f'<rect x="{left:.2f}" y="{base - wall["height"] / scale:.2f}" width="{right - left:.2f}" '
                     f'height="{wall["height"] / scale:.2f}" fill="#f1efe9"/>')
            for op in openings.get(wall["id"], []):
                ox_ = [X(corner[axis]) for corner in opening_outline(wall, op)]
                l_, r_ = min(ox_), max(ox_)
                y_top = base - (op.get("sill", 0) + op["height"]) / scale
                fill = "#cfe3ee" if op["type"] == "window" else "#d9c6ad"
                s.append(f'<rect x="{l_:.2f}" y="{y_top:.2f}" width="{r_ - l_:.2f}" height="{op["height"] / scale:.2f}" fill="{fill}"/>')
                s.append(f'<text x="{(l_ + r_) / 2:.2f}" y="{y_top - 1:.2f}" font-size="2.2" text-anchor="middle" '
                         f'fill="#111" stroke="none">{escape(op["id"])}</text>')
        s.append(f'<text x="{cx:.2f}" y="{base + 7:.2f}" font-size="3.4" font-weight="bold" text-anchor="middle" '
                 f'fill="#111" stroke="none">{name} elevation</text>')
        s.append(f'<text x="{cx:.2f}" y="{base + 11.5:.2f}" font-size="2.4" text-anchor="middle" fill="#111" '
                 f'stroke="none">width {width:.0f} · height {top:.0f}</text></g>')
    ty = sheet_h - MARGIN - TITLE_H
    s.append(f'<line x1="{MARGIN}" y1="{ty}" x2="{sheet_w - MARGIN}" y2="{ty}" stroke="#111" stroke-width="0.35"/>')
    s.append(f'<g fill="#111"><text x="{MARGIN + 4}" y="{ty + 9}" font-size="4" font-weight="bold">{escape(project_name)}</text>'
             f'<text x="{MARGIN + 4}" y="{ty + 16}" font-size="3.4">Elevations</text>'
             f'<text x="{MARGIN + 4}" y="{ty + 22}" font-size="2.4">All dimensions in millimetres. Not for construction. '
             'Requires professional review.</text>'
             f'<text x="{sheet_w - MARGIN - 56}" y="{ty + 9}" font-size="3.4" font-weight="bold">{escape(drawing_no)}</text>'
             f'<text x="{sheet_w - MARGIN - 56}" y="{ty + 15}" font-size="3">1:{scale} @ {sheet}</text>'
             f'<text x="{sheet_w - MARGIN - 56}" y="{ty + 21}" font-size="3">{escape(revision)} · {escape(status)}</text></g>')
    s.append('</svg>')
    out.parent.mkdir(parents=True, exist_ok=True)
    out.write_text("\n".join(s), encoding="utf-8")
    return {"path": str(out), "scale": f"1:{scale}", "views": {k: len(v) for k, v in views.items()}}
