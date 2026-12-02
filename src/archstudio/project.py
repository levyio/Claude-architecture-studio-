"""A project: one folder, one canonical record, one index.

    <project>/
      studio.project.json     the project record (units, coordinates, brief, stage)
      _studio/                index, audit log, workflow state, RFIs, handoffs
      00_brief/               brief, client documents
      01_survey/originals/    photos, scans, existing drawings — never modified
      01_survey/derived/      anything reconstructed from the originals
      02_site/                GIS, terrain, context
      03_model/               canonical building model + native CAD/BIM files
      04_drawings/            plans, sections, elevations, details
      05_bim/                 IFC and model checks
      06_visuals/             renders, walkthroughs
      07_analysis/            climate, daylight, energy, quantities, cost
      08_specification/       outline and full specification, schedules
      09_reports/             design statements, reviews, compliance
      10_issue/               issued packages and transmittals
"""
from __future__ import annotations

import uuid
from pathlib import Path
from typing import Any

from . import __version__
from .common import StudioError, now_iso, read_json, slugify, write_json
from .paths import PROJECT_FILE, default_projects_dir, profile_path, set_active_project

FOLDERS = {
    "00_brief": "Brief and client documents",
    "01_survey/originals": "Source photos, scans and existing drawings (read-only)",
    "01_survey/derived": "Reconstructions made from the originals",
    "02_site": "Site, GIS, terrain and context",
    "03_model": "Canonical building model and native CAD/BIM files",
    "04_drawings": "Plans, sections, elevations and details",
    "05_bim": "IFC exports and model checks",
    "06_visuals": "Renders and walkthroughs",
    "07_analysis": "Climate, daylight, energy, quantities and cost",
    "08_specification": "Specification and schedules",
    "09_reports": "Design statements, reviews and compliance",
    "10_issue": "Issued packages and transmittals",
}
STUDIO_DIR = "_studio"


def new_project_record(name: str, *, number: str = "", client: str = "", address: str = "",
                       country: str = "", units: str = "metric") -> dict[str, Any]:
    profile = read_json(profile_path(), {}) or {}
    code = (slugify(name).replace("-", "")[:6] or "PRJ").upper()
    return {
        "schema_version": "1.0",
        "studio_version": __version__,
        "project_id": uuid.uuid4().hex[:12],
        "name": name,
        "number": number,
        "code": code,
        "client": client,
        "address": address,
        "jurisdiction": {"country": country or profile.get("country", ""), "notes": ""},
        "stage": "0",
        "created": now_iso(),
        "created_by": profile.get("name", ""),
        "originator": profile.get("practice_code", "STU"),
        "units": {
            "system": units,
            "length": "mm", "area": "m2", "volume": "m3", "angle": "deg",
            "display_length": "mm" if units == "metric" else "ft-in",
        },
        "coordinate_system": {
            "handedness": "right", "x": "east", "y": "north", "z": "up",
            "local_origin": "Inside south-west corner of the first surveyed space, finished floor level",
            "true_north_deg": 0.0,
            "crs": None,              # e.g. "EPSG:2154" once the site is georeferenced
            "site_origin": None,      # {"lat": .., "lon": .., "elevation_m": ..}
        },
        "scale_calibration": {
            "method": "none",        # none | tape-measurement | scan | known-object
            "reference": "",
            "confidence": 0.0,
            "note": "Until a real measurement is recorded, reconstructed geometry is inferred.",
        },
        "classification": "Uniclass 2015",
        "brief": {},
    }


def project_file(project: Path) -> Path:
    return project / PROJECT_FILE


def studio_dir(project: Path) -> Path:
    return project / STUDIO_DIR


def load_project(project: Path) -> dict[str, Any]:
    record = read_json(project_file(project))
    if record is None:
        raise StudioError(f"{project} is not a studio project (no {PROJECT_FILE}).")
    return record


def save_project(project: Path, record: dict[str, Any]) -> None:
    record["modified"] = now_iso()
    write_json(project_file(project), record)


def create_project(name: str, path: Path | None = None, **fields: Any) -> Path:
    if not name.strip():
        raise StudioError("A project needs a name.")
    project = (path or default_projects_dir() / slugify(name)).expanduser().resolve()
    if project_file(project).exists():
        raise StudioError(f"A project already exists at {project}.")
    project.mkdir(parents=True, exist_ok=True)
    for folder, purpose in FOLDERS.items():
        target = project / folder
        target.mkdir(parents=True, exist_ok=True)
        keep = target / "README.md"
        if not keep.exists():
            keep.write_text(f"# {folder}\n\n{purpose}.\n", encoding="utf-8")
    studio_dir(project).mkdir(exist_ok=True)
    save_project(project, new_project_record(name, **fields))
    gitignore = project / ".gitignore"
    if not gitignore.exists():
        gitignore.write_text("# Large or regenerable outputs\n06_visuals/**/frames/\n*.blend1\n_studio/.lock\n", encoding="utf-8")
    set_active_project(project)
    # Imported lazily: these modules import this one.
    from . import audit, department, index
    audit.record(project, "project.created", {"name": name})
    department.init_state(project)
    index.scan(project, actor="document-controller")
    return project
