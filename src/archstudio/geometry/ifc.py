"""IFC4 export from the canonical model, plus read-back validation.

Walls, slabs and spaces are extruded solids. Doors and windows are real
openings (IfcOpeningElement voiding the wall, filled by IfcDoor / IfcWindow).
Each element carries its stable studio id and its provenance in the
`ArchStudio_Provenance` property set, so a reviewer can see in any IFC viewer
which geometry was measured and which was inferred.
"""
from __future__ import annotations

import math
from pathlib import Path

from ..common import StudioError
from .model import model_facts, polygon_area, wall_axes, wall_length


def _ifc():
    try:
        import ifcopenshell
        import ifcopenshell.api
        import ifcopenshell.guid
    except ImportError as exc:  # pragma: no cover
        raise StudioError("IFC export needs the 'ifcopenshell' package.") from exc
    return ifcopenshell


def export_ifc(model: dict, out: Path, *, project_name: str = "", author: str = "",
               organization: str = "", site_name: str = "Site") -> dict:
    ifcopenshell = _ifc()
    api = ifcopenshell.api
    f = api.run("project.create_file", version="IFC4")
    project = api.run("root.create_entity", f, ifc_class="IfcProject",
                      name=project_name or model.get("name", "Project"))
    api.run("unit.assign_unit", f, length={"is_metric": True, "raw": "MILLIMETERS"},
            area={"is_metric": True, "raw": "METERS"}, volume={"is_metric": True, "raw": "METERS"})
    ctx = api.run("context.add_context", f, context_type="Model")
    body = api.run("context.add_context", f, context_type="Model", context_identifier="Body",
                   target_view="MODEL_VIEW", parent=ctx)
    site = api.run("root.create_entity", f, ifc_class="IfcSite", name=site_name)
    building = api.run("root.create_entity", f, ifc_class="IfcBuilding",
                       name=model.get("name", "Building"))
    api.run("aggregate.assign_object", f, relating_object=project, products=[site])
    api.run("aggregate.assign_object", f, relating_object=site, products=[building])

    origin = f.createIfcCartesianPoint((0.0, 0.0, 0.0))
    z_dir = f.createIfcDirection((0.0, 0.0, 1.0))
    x_dir = f.createIfcDirection((1.0, 0.0, 0.0))

    def placement(x: float, y: float, z: float, relative_to=None, ux: float = 1.0, uy: float = 0.0):
        axis = f.createIfcAxis2Placement3D(
            f.createIfcCartesianPoint((float(x), float(y), float(z))), z_dir,
            f.createIfcDirection((float(ux), float(uy), 0.0)))
        return f.createIfcLocalPlacement(relative_to, axis)

    def extruded_polygon(points: list, depth: float):
        pts = [f.createIfcCartesianPoint((float(x), float(y))) for x, y in points]
        pts.append(pts[0])
        profile = f.createIfcArbitraryClosedProfileDef("AREA", None, f.createIfcPolyline(pts))
        solid = f.createIfcExtrudedAreaSolid(
            profile, f.createIfcAxis2Placement3D(origin, z_dir, x_dir), z_dir, float(depth))
        rep = f.createIfcShapeRepresentation(body, "Body", "SweptSolid", [solid])
        return f.createIfcProductDefinitionShape(None, None, [rep])

    def tag(entity, element: dict):
        if hasattr(entity, "Tag"):          # IfcSpace has no Tag attribute
            entity.Tag = element["id"]
        prov = element.get("provenance", {})
        pset = api.run("pset.add_pset", f, product=entity, name="ArchStudio_Provenance")
        api.run("pset.edit_pset", f, pset=pset, properties={
            "StableId": element["id"],
            "Status": prov.get("status", ""),
            "Source": prov.get("source", ""),
            "Confidence": float(prov.get("confidence", 0.0)),
        })

    site.ObjectPlacement = placement(0, 0, 0)
    building.ObjectPlacement = placement(0, 0, 0, site.ObjectPlacement)

    storeys = {}
    for level in model["levels"]:
        storey = api.run("root.create_entity", f, ifc_class="IfcBuildingStorey", name=level["name"])
        storey.Elevation = float(level["elevation"])
        storey.ObjectPlacement = placement(0, 0, level["elevation"], building.ObjectPlacement)
        api.run("aggregate.assign_object", f, relating_object=building, products=[storey])
        storeys[level["id"]] = storey

    wall_entities = {}
    for wall in model["walls"]:
        storey = storeys[wall["level"]]
        (ux, uy), _ = wall_axes(wall)
        length, t = wall_length(wall), wall["thickness"]
        ent = api.run("root.create_entity", f, ifc_class="IfcWall", name=wall.get("name") or wall["id"],
                      predefined_type="SOLIDWALL")
        # Local frame: origin at wall start, X along the wall, body centred on the axis.
        ent.ObjectPlacement = placement(wall["start"][0], wall["start"][1], 0,
                                        storey.ObjectPlacement, ux, uy)
        ent.Representation = extruded_polygon(
            [(0, -t / 2), (length, -t / 2), (length, t / 2), (0, t / 2)], wall["height"])
        api.run("spatial.assign_container", f, relating_structure=storey, products=[ent])
        pset = api.run("pset.add_pset", f, product=ent, name="Pset_WallCommon")
        api.run("pset.edit_pset", f, pset=pset, properties={
            "IsExternal": bool(wall.get("external")), "LoadBearing": False})
        qto = api.run("pset.add_qto", f, product=ent, name="Qto_WallBaseQuantities")
        api.run("pset.edit_qto", f, qto=qto, properties={
            "Length": float(length), "Width": float(t), "Height": float(wall["height"])})
        tag(ent, wall)
        wall_entities[wall["id"]] = ent

    walls = {w["id"]: w for w in model["walls"]}
    for op in model["openings"]:
        wall, host = walls[op["wall"]], wall_entities[op["wall"]]
        t = wall["thickness"]
        a = op["offset"] - op["width"] / 2
        opening = api.run("root.create_entity", f, ifc_class="IfcOpeningElement",
                          name=f"Opening for {op['id']}", predefined_type="OPENING")
        opening.ObjectPlacement = placement(a, 0, op.get("sill", 0.0), host.ObjectPlacement)
        # Slightly thicker than the wall so the void cuts cleanly through both faces.
        opening.Representation = extruded_polygon(
            [(0, -t / 2 - 10), (op["width"], -t / 2 - 10), (op["width"], t / 2 + 10), (0, t / 2 + 10)],
            op["height"])
        f.createIfcRelVoidsElement(ifcopenshell.guid.new(), None, None, None, host, opening)
        cls = "IfcDoor" if op["type"] == "door" else "IfcWindow"
        filler = api.run("root.create_entity", f, ifc_class=cls, name=op["id"])
        filler.OverallWidth = float(op["width"])
        filler.OverallHeight = float(op["height"])
        filler.ObjectPlacement = placement(0, 0, 0, opening.ObjectPlacement)
        leaf = 40.0
        filler.Representation = extruded_polygon(
            [(0, -leaf / 2), (op["width"], -leaf / 2), (op["width"], leaf / 2), (0, leaf / 2)],
            op["height"])
        f.createIfcRelFillsElement(ifcopenshell.guid.new(), None, None, None, opening, filler)
        api.run("spatial.assign_container", f, relating_structure=storeys[wall["level"]],
                products=[filler])
        tag(filler, op)

    for slab in model.get("slabs", []):
        storey = storeys[slab["level"]]
        ent = api.run("root.create_entity", f, ifc_class="IfcSlab", name=slab.get("name") or slab["id"],
                      predefined_type="FLOOR")
        ent.ObjectPlacement = placement(0, 0, -slab["thickness"], storey.ObjectPlacement)
        ent.Representation = extruded_polygon(slab["polygon"], slab["thickness"])
        api.run("spatial.assign_container", f, relating_structure=storey, products=[ent])
        tag(ent, slab)

    level_height = {lv["id"]: lv["height"] for lv in model["levels"]}
    for space in model["spaces"]:
        storey = storeys[space["level"]]
        ent = api.run("root.create_entity", f, ifc_class="IfcSpace", name=space["id"],
                      predefined_type="INTERNAL")
        ent.LongName = space["name"]
        ent.ObjectPlacement = placement(0, 0, 0, storey.ObjectPlacement)
        ent.Representation = extruded_polygon(space["polygon"], level_height[space["level"]])
        api.run("aggregate.assign_object", f, relating_object=storey, products=[ent])
        area = polygon_area(space["polygon"]) / 1e6
        qto = api.run("pset.add_qto", f, product=ent, name="Qto_SpaceBaseQuantities")
        api.run("pset.edit_qto", f, qto=qto, properties={
            "NetFloorArea": float(area), "Height": float(level_height[space["level"]])})
        tag(ent, space)

    if author or organization:
        try:
            person = api.run("owner.add_person", f, identification=author or "author",
                             family_name=author or "author", given_name="")
            org = api.run("owner.add_organisation", f, identification=organization or "org",
                          name=organization or "org")
            api.run("owner.add_person_and_organisation", f, person=person, organisation=org)
        except Exception:
            pass  # Ownership metadata is optional; geometry and data are unaffected.

    out.parent.mkdir(parents=True, exist_ok=True)
    f.write(str(out))
    return check_ifc(out, model)


def check_ifc(path: Path, model: dict | None = None) -> dict:
    """Open the file again, run schema validation and compare against the model."""
    ifcopenshell = _ifc()
    import ifcopenshell.util.element as uel
    import ifcopenshell.validate

    f = ifcopenshell.open(str(path))
    logger = ifcopenshell.validate.json_logger()
    ifcopenshell.validate.validate(f, logger)
    issues = [str(s.get("message", s))[:200] for s in logger.statements]
    spaces = f.by_type("IfcSpace")
    areas = {}
    for sp in spaces:
        q = uel.get_psets(sp, qtos_only=True).get("Qto_SpaceBaseQuantities", {})
        areas[sp.Name] = round(float(q.get("NetFloorArea", 0.0)), 3)
    prov = {}
    for el in f.by_type("IfcElement") + spaces:
        p = uel.get_psets(el).get("ArchStudio_Provenance")
        if p:
            prov[p.get("StableId")] = p.get("Status")
    report = {
        "path": str(path),
        "schema": f.schema,
        "length_unit": next((u.Prefix or "") + u.Name for u in f.by_type("IfcSIUnit")
                            if u.UnitType == "LENGTHUNIT"),
        "validation_issues": issues,
        "counts": {cls: len(f.by_type(cls)) for cls in
                   ("IfcBuildingStorey", "IfcWall", "IfcDoor", "IfcWindow",
                    "IfcOpeningElement", "IfcSlab", "IfcSpace")},
        "space_areas_m2": areas,
        "elements_with_provenance": len(prov),
    }
    if model is not None:
        facts = model_facts(model)
        expected = {s["id"]: s["area_m2"] for s in facts["spaces"]}
        mismatches = [k for k, v in expected.items()
                      if not math.isclose(areas.get(k, -1), v, abs_tol=0.001)]
        ids = {e["id"] for g in ("spaces", "walls", "openings", "slabs") for e in model.get(g, [])}
        report["matches_model"] = (
            not mismatches
            and report["counts"]["IfcWall"] == len(model["walls"])
            and report["counts"]["IfcDoor"] == facts["totals"]["door_count"]
            and report["counts"]["IfcWindow"] == facts["totals"]["window_count"]
            and ids == set(prov))
        report["area_mismatches"] = mismatches
    report["ok"] = not issues and report.get("matches_model", True)
    return report
