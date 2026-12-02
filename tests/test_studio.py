"""Smoke tests: each one runs the real code path and checks a real output."""
import asyncio
import json
import os
import shutil
import stat
import sys
from pathlib import Path

import pytest

from archstudio import audit, climate, contracts, department, index, intake, registry, secrets
from archstudio.common import StudioError
from archstudio.geometry import drawings, ifc
from archstudio.geometry.model import (MODEL_FILE, load_model, model_facts, rect_room_model,
                                       save_model, validate_model)
from archstudio.paths import credentials_path
from archstudio.render import find_blender

REPO = Path(__file__).resolve().parents[1]


# ── Credentials ──────────────────────────────────────────────────────────────

def test_credentials_file_is_private_and_complete():
    path = credentials_path()
    values = secrets.load()
    for name in secrets.GENERATORS:
        assert values[name], name
    assert len(values["STUDIO_AUDIT_KEY"]) >= 40
    assert values["STUDIO_OPERATOR_PIN"].isdigit() and len(values["STUDIO_OPERATOR_PIN"]) == 8
    if sys.platform != "win32":
        assert stat.S_IMODE(path.stat().st_mode) == 0o600
        assert stat.S_IMODE(path.parent.stat().st_mode) == 0o700
    assert REPO not in path.resolve().parents, "credentials must live outside the repo"


def test_setup_never_overwrites_existing_credentials():
    before = secrets.load()
    _, created = secrets.ensure_generated()
    assert created == [] and secrets.load() == before


def test_credentials_can_be_changed_rotated_and_backed_up(tmp_path):
    old = secrets.load()["STUDIO_OPERATOR_PIN"]
    secrets.set_value("STUDIO_OPERATOR_PIN", "13572468")
    assert secrets.verify_pin("13572468") and not secrets.verify_pin(old)
    key = secrets.load()["STUDIO_AUDIT_KEY"]
    secrets.rotate("STUDIO_AUDIT_KEY")
    assert secrets.load()["STUDIO_AUDIT_KEY"] != key
    secrets.set_value("OPENTOPOGRAPHY_API_KEY", "user-pasted-key")
    with pytest.raises(StudioError):
        secrets.rotate("OPENTOPOGRAPHY_API_KEY")      # third-party keys are never generated
    backup = secrets.export_encrypted(tmp_path / "backup.enc", "correct horse")
    assert b"user-pasted-key" not in backup.read_bytes()
    secrets.set_value("OPENTOPOGRAPHY_API_KEY", "changed")
    with pytest.raises(StudioError):
        secrets.import_encrypted(backup, "wrong passphrase")
    secrets.import_encrypted(backup, "correct horse")
    assert secrets.load()["OPENTOPOGRAPHY_API_KEY"] == "user-pasted-key"


def test_masking_never_shows_a_whole_secret():
    value = secrets.load()["STUDIO_AUDIT_KEY"]
    assert value not in secrets.mask(value)


# ── Reference room: known dimensions in, the same dimensions out ─────────────

def test_reference_room_quantities_are_exact():
    model = rect_room_model(5000, 4000, 2700, 200)
    assert validate_model(model) == []
    assert contracts.problems("building-model", model) == []
    t = model_facts(model)["totals"]
    assert t["net_internal_area_m2"] == 20.0
    assert (t["external_width_mm"], t["external_depth_mm"]) == (5400.0, 4400.0)
    assert t["slab_area_m2"] == 23.76
    # Wall plan area equals external footprint minus internal area: no overlaps at corners.
    wall_plan_area = sum(w["length_m"] * w["thickness_mm"] / 1000 for w in model_facts(model)["walls"])
    assert wall_plan_area == pytest.approx(5.4 * 4.4 - 20.0)


def test_invalid_models_are_rejected(project):
    model = rect_room_model()
    model["openings"][0]["width"] = 9000            # wider than its wall
    model["walls"][0]["provenance"]["status"] = "guessed"
    problems = validate_model(model)
    assert any("does not fit" in p for p in problems) and any("provenance" in p for p in problems)
    with pytest.raises(StudioError):
        save_model(project, model)
    for field, value in (("width", -900), ("height", 0), ("sill", -1)):
        bad = rect_room_model()
        bad["openings"][0][field] = value
        assert validate_model(bad), f"{field}={value} must be rejected"
    assert validate_model({"schema_version": "1.0"})              # malformed input gives problems, not a crash
    twin = rect_room_model()
    twin["openings"].append(dict(twin["openings"][0], id="D-002"))          # a second door in the same place
    assert any("overlap" in p for p in validate_model(twin))
    stacked = rect_room_model()
    stacked["openings"].append(dict(stacked["openings"][0], id="WN-009", type="window", height=400, sill=2200))
    assert validate_model(stacked) == []                                    # a fanlight above the door is fine


def test_plan_svg_and_dxf_carry_the_right_dimensions(tmp_path):
    model = rect_room_model()
    svg = drawings.plan_svg(model, tmp_path / "plan.svg", project_name="Ref")
    text = (tmp_path / "plan.svg").read_text()
    assert svg["scale"] == "1:50" and 'width="420mm"' in text
    for dim in (">5400<", ">4400<", ">5000<", ">4000<"):
        assert dim in text
    assert "INFERRED" not in text
    dxf = drawings.plan_dxf(model, tmp_path / "plan.dxf")
    assert dxf["audit_errors"] == 0 and dxf["units"] == "mm"
    assert dxf["wall_extent_mm"] == [5400.0, 4400.0]
    assert dxf["dimension_values"] == [4000.0, 4400.0, 5000.0, 5400.0]
    assert (dxf["walls"], dxf["doors"], dxf["windows"]) == (4, 1, 1)
    assert dxf["stable_ids"] == ["D-001", "SP-001", "W-001", "W-002", "W-003", "W-004", "WN-001"]
    el = drawings.elevations_svg(model, tmp_path / "el.svg", project_name="Ref")
    assert el["views"] == {"South": 1, "East": 1, "North": 1, "West": 1}


def test_diagonal_walls_appear_in_the_elevations(tmp_path):
    import math
    model = rect_room_model()
    c, s_ = math.cos(math.radians(45)), math.sin(math.radians(45))
    rot = lambda p: [p[0] * c - p[1] * s_, p[0] * s_ + p[1] * c]
    for wall in model["walls"]:
        wall["start"], wall["end"] = rot(wall["start"]), rot(wall["end"])
    for group in ("spaces", "slabs"):
        for item in model[group]:
            item["polygon"] = [rot(p) for p in item["polygon"]]
    assert validate_model(model) == []
    el = drawings.elevations_svg(model, tmp_path / "el.svg")
    assert el["views"] == {"South": 2, "East": 2, "North": 2, "West": 2}   # each wall shows in two views
    text = (tmp_path / "el.svg").read_text()
    assert text.count(">D-001<") == 2 and text.count(">WN-001<") == 2


def test_rotated_rooms_get_no_false_dimensions_and_north_follows_the_site(tmp_path):
    import math
    model = rect_room_model()
    c, s_ = math.cos(math.radians(45)), math.sin(math.radians(45))
    rot = lambda p: [p[0] * c - p[1] * s_, p[0] * s_ + p[1] * c]
    for wall in model["walls"]:
        wall["start"], wall["end"] = rot(wall["start"]), rot(wall["end"])
    for group in ("spaces", "slabs"):
        for item in model[group]:
            item["polygon"] = [rot(p) for p in item["polygon"]]
    drawings.plan_svg(model, tmp_path / "rot.svg", true_north_deg=90)
    text = (tmp_path / "rot.svg").read_text()
    assert ">6364<" not in text and "6364 ×" not in text          # no bounding-box "room size"
    assert "20.00 m²" in text                                      # the area is still right
    assert 'id="north"' in text and 'transform="rotate(90.00' in text
    dxf = drawings.plan_dxf(model, tmp_path / "rot.dxf")
    assert dxf["dimensions"] == 2                                  # overall only, no per-room chains
    drawings.plan_svg(rect_room_model(), tmp_path / "plain.svg")
    assert 'transform="rotate(0.00' in (tmp_path / "plain.svg").read_text()


def test_inferred_geometry_is_flagged_on_the_drawing(tmp_path):
    model = rect_room_model(status="inferred", source="photo", confidence=0.4)
    drawings.plan_svg(model, tmp_path / "plan.svg")
    assert "CONTAINS INFERRED GEOMETRY" in (tmp_path / "plan.svg").read_text()
    assert model_facts(model)["dimensionally_reliable"] is False


def test_ifc_validates_and_matches_the_model(tmp_path):
    model = rect_room_model()
    report = ifc.export_ifc(model, tmp_path / "model.ifc", project_name="Ref")
    assert report["ok"] and report["schema"] == "IFC4" and report["validation_issues"] == []
    assert report["counts"]["IfcWall"] == 4 and report["counts"]["IfcOpeningElement"] == 2
    assert report["space_areas_m2"] == {"SP-001": 20.0}
    assert report["elements_with_provenance"] == 8
    assert report["length_unit"] == "MILLIMETRE"


def test_orientation_follows_true_north():
    model = rect_room_model()
    north_wall = next(w for w in model["walls"] if w["id"] == "W-003")
    assert drawings.compass(drawings.wall_bearing(model, north_wall, 0)) == "N"
    assert drawings.compass(drawings.wall_bearing(model, north_wall, 90)) == "W"


# ── Project index ────────────────────────────────────────────────────────────

def test_index_tracks_files_revisions_and_originals(project, tmp_path):
    photo = tmp_path / "IMG_0001.jpg"
    photo.write_bytes(b"\xff\xd8 original pixels")
    entry = index.import_file(project, photo)
    assert entry["role"] == "original" and entry["kind"] == "image" and entry["id"].startswith("F-")
    assert photo.read_bytes() == b"\xff\xd8 original pixels"          # source untouched
    note = project / "09_reports" / "note.md"
    note.write_text("v1")
    index.scan(project)
    first = index.find(project, "09_reports/note.md")
    note.write_text("v2")
    index.scan(project)
    second = index.find(project, "09_reports/note.md")
    assert (first["revision"], second["revision"]) == ("P01", "P02") and first["id"] == second["id"]
    assert index.verify(project)["ok"]
    (project / entry["path"]).write_bytes(b"tampered")
    for _ in range(2):                      # a scan must not accept the change as the new baseline
        assert index.scan(project)["originals_modified"] == [entry["path"]]
        report = index.verify(project)
        assert any(p["problem"] == "ORIGINAL MODIFIED" for p in report["problems"])
    assert index.find(project, entry["id"])["sha256"] == entry["sha256"]
    (project / entry["path"]).write_bytes(b"\xff\xd8 original pixels")
    index.scan(project)
    assert index.verify(project)["ok"] and "integrity" not in index.find(project, entry["id"])
    assert contracts.check_project(project)["_studio/index.json"] == []
    with pytest.raises(StudioError):
        index.import_file(project, credentials_path())       # credentials can never be pulled into a project


def test_renamed_and_moved_files_keep_their_id_and_history(project):
    report = project / "09_reports" / "draft.md"
    report.write_text("design statement")
    first = index.register(project, "09_reports/draft.md", actor="compliance-reviewer", task="S3-09",
                           title="Design statement")
    index.update(project, first["id"], state="SHARED")
    report.rename(project / "10_issue" / "design-statement.md")
    result = index.scan(project)
    assert result["moved"] == [{"id": first["id"], "from": "09_reports/draft.md", "to": "10_issue/design-statement.md"}]
    assert result["added"] == [] and result["missing"] == []
    moved = index.find(project, first["id"])
    assert moved["path"] == "10_issue/design-statement.md" and moved["discipline"] == "issue"
    assert (moved["task"], moved["title"], moved["state"], moved["revision"]) == ("S3-09", "Design statement", "SHARED", "P01")
    assert len(index.load(project)["files"]) == 1 and index.verify(project)["ok"]


def test_importing_a_folder_keeps_its_structure(project, tmp_path):
    bundle = tmp_path / "scan"
    (bundle / "buffers").mkdir(parents=True)
    (bundle / "room.gltf").write_text('{"buffers": [{"uri": "buffers/mesh.bin"}]}')
    (bundle / "buffers" / "mesh.bin").write_bytes(b"mesh")
    entries = index.import_path(project, bundle)
    assert sorted(e["path"] for e in entries) == ["01_survey/originals/scan/buffers/mesh.bin",
                                                  "01_survey/originals/scan/room.gltf"]
    assert all(e["role"] == "original" for e in entries)
    again = index.import_path(project, bundle)                     # same content: nothing duplicated
    assert [e["id"] for e in again] == [e["id"] for e in entries]
    (bundle / "buffers" / "mesh.bin").write_bytes(b"a different mesh")
    third = index.import_path(project, bundle)                     # changed bundle goes beside the first, whole
    assert sorted(e["path"] for e in third) == ["01_survey/originals/scan_1/buffers/mesh.bin",
                                                "01_survey/originals/scan_1/room.gltf"]
    assert index.verify(project)["ok"]
    # Folders the index ignores are not copied in, so the import cannot fail half way.
    repo_like = tmp_path / "asset"
    (repo_like / ".git").mkdir(parents=True)
    (repo_like / ".git" / "HEAD").write_text("ref: refs/heads/main")
    (repo_like / "__pycache__").mkdir()
    (repo_like / "__pycache__" / "x.pyc").write_bytes(b"0")
    (repo_like / "model.gltf").write_text("{}")
    assert [e["path"] for e in index.import_path(project, repo_like)] == ["01_survey/originals/asset/model.gltf"]
    assert not (project / "01_survey/originals/asset/.git").exists()
    empty = tmp_path / "empty"
    empty.mkdir()
    with pytest.raises(StudioError):
        index.import_path(project, empty)


def test_index_knows_which_program_owns_a_file():
    assert index.classify("03_model/house.blend")["program"] == "Blender"
    assert index.classify("03_model/part.FCStd")["program"] == "FreeCAD"
    assert index.classify("05_bim/model.ifc") == {"kind": "bim", "program": "IFC", "discipline": "bim", "role": "working"}
    assert index.classify("01_survey/originals/scan.e57")["role"] == "original"


def test_audit_log_detects_tampering(project):
    assert audit.verify(project)["ok"]
    log = project / audit.LOG
    original = log.read_text()
    lines = original.splitlines()
    lines[0] = lines[0].replace("project.created", "project.erased")
    log.write_text("\n".join(lines) + "\n")
    assert not audit.verify(project)["ok"]
    # Forging the LAST event and deleting its signature must not pass either.
    lines = original.splitlines()
    last = json.loads(lines[-1])
    last.pop("sig")
    last["actor"] = "someone-else"
    lines[-1] = json.dumps(last, sort_keys=True)
    log.write_text("\n".join(lines) + "\n")
    result = audit.verify(project)
    assert not result["ok"] and "not signed" in result["problems"][-1]


# ── Intake and RFIs ──────────────────────────────────────────────────────────

def test_missing_required_answers_become_rfis_and_block_the_brief(project):
    department.run(project)
    state = department.load_state(project)["tasks"]
    assert state["S0-01"]["status"] == "done" and state["S0-02"]["status"] == "awaiting_info"
    rfis = intake.open_rfis(project)
    assert {r["question_id"] for r in rfis} >= {"project.type", "brief.spaces"}
    assert all("S0-02" in r["blocks"] for r in rfis if r["question_id"] == "project.type")
    intake.set_answer(project, "project.type", "extension")
    assert "project.type" not in {r["question_id"] for r in intake.open_rfis(project)}
    with pytest.raises(StudioError):
        intake.set_answer(project, "project.type", "castle")


def test_pointing_at_files_copies_and_indexes_them(project, tmp_path):
    folder = tmp_path / "phone"
    folder.mkdir()
    (folder / "a.jpg").write_bytes(b"a")
    (folder / "b.jpg").write_bytes(b"b")
    ids = intake.set_answer(project, "files.photos", str(folder))
    assert len(ids) == 2
    assert len(index.query(project, kind="image")) == 2
    intake.set_answer(project, "survey.reference_dimension", "north wall 4.82 m, tape")
    from archstudio.project import load_project
    assert load_project(project)["scale_calibration"]["method"] == "tape-measurement"


# ── Department ───────────────────────────────────────────────────────────────

def test_department_definition_is_consistent():
    spec = department.spec()
    ids = {t["id"] for t in spec["tasks"]}
    roles = {r["id"] for r in spec["roles"]}
    known_tools = {e["id"] for e in registry.integrations()}
    assert len(spec["roles"]) == 14
    for t in spec["tasks"]:
        assert set(t["depends_on"]) <= ids and t["role"] in roles
        assert set(t["tools"]) <= known_tools, t["id"]
        if t["runner"].startswith("auto:"):
            from archstudio import deliverables
            assert hasattr(deliverables, "run_" + t["runner"].split(":")[1]), t["runner"]
    for r in spec["roles"]:
        assert set(r["tools"]) <= known_tools, r["id"]
    waves = department.waves()
    assert all(waves[d] < waves[t["id"]] for t in spec["tasks"] for d in t["depends_on"])
    stage1 = [t["id"] for t in spec["tasks"] if t["stage"] == "1"]
    assert len({waves[i] for i in stage1}) == 1 and len(stage1) == 5      # five tasks in parallel


@pytest.mark.skipif(find_blender()["mode"] == "none", reason="no Blender or bpy available")
def test_concept_stage_runs_end_to_end(briefed):
    events = []
    department.run(briefed, on_event=lambda kind, data: events.append((kind, data)))
    state = department.load_state(briefed)["tasks"]
    for task in ("S0-01", "S0-02", "S1-01", "S1-03", "S1-04", "S2-01", "S2-02", "S2-03", "S2-04",
                 "S2-05", "S2-06", "S2-07", "S2-08"):
        assert state[task]["status"] == "done", (task, state[task])
    assert state["S1-02"]["status"] == "skipped"
    assert state["S3-01"]["status"] == "out_of_scope"
    parallel = [d["tasks"] for k, d in events if k == "wave" and len(d["tasks"]) > 1]
    assert ["S2-02", "S2-03", "S2-04", "S2-05", "S2-06"] in parallel
    for rel in ("00_brief/project-brief.md", "04_drawings/A-100_ground-floor-plan.dxf", "05_bim/model.ifc",
                "06_visuals/render_exterior.png", "06_visuals/scene.blend", "07_analysis/area-schedule.csv",
                "09_reports/stage-2-concept-report.md", "09_reports/stage-2-review.md"):
        assert (briefed / rel).stat().st_size > 0, rel
        assert index.find(briefed, rel)["task"], rel
    assert "9/9 checks pass" in state["S2-08"]["summary"]
    assert index.verify(briefed)["ok"] and audit.verify(briefed)["ok"]
    assert all(not errs for errs in contracts.check_project(briefed).values())

    # The regulatory register is agent work: the gate stays shut until it exists.
    assert state["S1-05"]["status"] == "ready" and state["S2-G"]["status"] == "waiting"
    handoff = department.claim(briefed, "S1-05", "compliance-reviewer")
    assert contracts.problems("handoff", handoff) == []
    assert handoff["required_outputs"] == ["09_reports/regulatory-register.md"]
    with pytest.raises(StudioError):
        department.complete(briefed, "S1-05", actor="compliance-reviewer", summary="done")   # no file yet
    (briefed / "09_reports/regulatory-register.md").write_text("# Regulatory register\n")
    department.complete(briefed, "S1-05", actor="compliance-reviewer", summary="Register drafted.")

    # Sign-off: agents cannot close it, a wrong PIN is refused, the right PIN advances the stage.
    assert department.board(briefed)["awaiting_approval"] == ["S2-G"]
    with pytest.raises(StudioError):
        department.complete(briefed, "S2-G", actor="project-lead", summary="approved by agent")
    with pytest.raises(StudioError):
        department.approve(briefed, "S2-G", "00000000")
    department.approve(briefed, "S2-G", secrets.load()["STUDIO_OPERATOR_PIN"], comment="Go ahead")
    from archstudio.project import load_project
    assert load_project(briefed)["stage"] == "3"
    assert department.board(briefed)["progress"]["percent"] == 100


def _set_many(args):
    project, task_id = args
    from archstudio import department as dept
    for i in range(5):
        dept.set_status(Path(project), task_id, "in_progress", by=f"worker-{task_id}", note=f"step {i}")
        dept.refresh(Path(project))
    return task_id


def test_parallel_agents_do_not_lose_each_others_updates(briefed):
    from concurrent.futures import ProcessPoolExecutor
    ids = [t["id"] for t in department.tasks()][:12]
    with ProcessPoolExecutor(max_workers=6) as pool:
        assert sorted(pool.map(_set_many, [(str(briefed), i) for i in ids])) == sorted(ids)
    state = department.load_state(briefed)["tasks"]
    for i in ids:
        assert (state[i]["status"], state[i]["by"], state[i]["note"]) == ("in_progress", f"worker-{i}", "step 4"), i
    assert audit.verify(briefed)["ok"]                             # 60 concurrent appends, chain intact


def test_blocked_tasks_are_retried_on_the_next_run(briefed, monkeypatch):
    from archstudio import render
    with monkeypatch.context() as patch:
        patch.setattr(render, "find_blender", lambda: {"mode": "none", "path": ""})
        department.run(briefed)
        state = department.load_state(briefed)["tasks"]
        assert state["S2-05"]["status"] == "blocked" and "No Blender found" in state["S2-05"]["note"]
        assert state["S2-07"]["status"] == "waiting"               # the report waits for the visuals
        assert "Blocked: S2-05" in department.render_board(briefed)
    if find_blender()["mode"] == "none":
        pytest.skip("no Blender or bpy available to recover with")
    department.run(briefed)
    state = department.load_state(briefed)["tasks"]
    assert state["S2-05"]["status"] == "done" and state["S2-07"]["status"] == "done"


def test_a_returned_stage_is_held_until_reworked_and_resubmitted(briefed):
    for task in department.tasks():
        if task["stage"] in ("0", "1", "2") and task["runner"] != "gate":
            department.set_status(briefed, task["id"], "done", by="test")
    department.refresh(briefed)
    pin = secrets.load()["STUDIO_OPERATOR_PIN"]
    with pytest.raises(StudioError):
        department.approve(briefed, "S2-G", pin, approved=False, comment="")       # a return needs a reason
    department.approve(briefed, "S2-G", pin, approved=False, comment="Window too small")
    # Running the department must not regenerate the same package and reopen the gate by itself.
    department.run(briefed)
    state = department.load_state(briefed)["tasks"]
    assert state["S2-G"]["status"] == "waiting" and "Window too small" in state["S2-G"]["note"]
    assert state["S2-02"]["status"] == "done" and department.board(briefed)["awaiting_approval"] == []
    with pytest.raises(StudioError):
        department.approve(briefed, "S2-G", pin)
    # Rework: reopening the model reopens everything built on it.
    reset = department.reopen(briefed, "S2-01", reason="Enlarge the window")
    assert {"S2-02", "S2-03", "S2-07", "S2-08"} <= set(reset)
    state = department.load_state(briefed)["tasks"]
    assert state["S2-01"]["status"] == "ready" and state["S2-02"]["status"] == "waiting"
    for task in department.tasks():
        if task["stage"] == "2" and task["runner"] != "gate":
            department.set_status(briefed, task["id"], "done", by="test")
    assert department.refresh(briefed)["tasks"]["S2-G"]["status"] == "waiting"    # still held
    with pytest.raises(StudioError):
        department.resubmit(briefed, "S2-G", summary="")
    department.resubmit(briefed, "S2-G", summary="Window widened to 1800")
    assert department.board(briefed)["awaiting_approval"] == ["S2-G"]
    department.approve(briefed, "S2-G", pin)
    assert all(not errs for errs in contracts.check_project(briefed).values())


def test_technical_scope_produces_schedules_quantities_and_an_issue_package(briefed):
    intake.set_answer(briefed, "outputs.stage", "technical")
    from archstudio import deliverables
    for task_id in ("S2-02", "S2-03", "S3-02", "S4-02", "S4-04", "S4-06", "S4-07"):
        task = department.task_by_id(task_id)
        result = getattr(deliverables, "run_" + task["runner"].split(":")[1])(briefed, task)
        for rel in result["outputs"]:
            index.register(briefed, rel, actor=task["role"], task=task_id)
    doors = (briefed / "08_specification/schedule-doors.csv").read_text().splitlines()
    assert doors[0] == "ID,Wall,Width mm,Height mm,Status" and doors[1].startswith("D-001,W-001,900")
    assert "Net internal floor area,20.0,m2" in (briefed / "07_analysis/quantities.csv").read_text()
    assert (briefed / "04_drawings/A-200_elevations.svg").is_file()
    assert (briefed / "10_issue/package/05_bim/model.ifc").is_file()
    assert "SHA-256" in (briefed / "10_issue/transmittal.md").read_text()


def test_issue_package_keeps_same_named_files_apart(briefed):
    from archstudio import deliverables
    for rel, text in (("04_drawings/review.md", "drawing review"), ("09_reports/review.md", "report review")):
        (briefed / rel).write_text(text)
        index.register(briefed, rel, actor="design-reviewer", task="S4-06")
    result = deliverables.run_issue(briefed, department.task_by_id("S4-07"))
    assert (briefed / "10_issue/package/04_drawings/review.md").read_text() == "drawing review"
    assert (briefed / "10_issue/package/09_reports/review.md").read_text() == "report review"
    transmittal = (briefed / "10_issue/transmittal.md").read_text()
    assert "04_drawings/review.md" in transmittal and "09_reports/review.md" in transmittal
    assert len(result["outputs"]) == len(set(result["outputs"]))


def test_an_open_rfi_holds_the_tasks_it_blocks(briefed):
    rfi = intake.raise_rfi(briefed, "Which way does the plot face?", raised_by="site-analyst",
                           blocks=["S1-03", "S1-05"])
    department.run(briefed)
    state = department.load_state(briefed)["tasks"]
    assert state["S1-03"]["status"] == "awaiting_info" and rfi["id"] in state["S1-03"]["note"]
    assert state["S1-05"]["status"] == "awaiting_info"
    assert state["S2-01"]["status"] == "waiting"                   # downstream work does not start either
    with pytest.raises(StudioError):
        department.claim(briefed, "S1-05", "compliance-reviewer")
    (briefed / "09_reports/regulatory-register.md").write_text("# Register\n")
    with pytest.raises(StudioError):
        department.complete(briefed, "S1-05", actor="compliance-reviewer", summary="done anyway")
    intake.answer_rfi(briefed, rfi["id"], "South-west")
    department.run(briefed)
    state = department.load_state(briefed)["tasks"]
    assert state["S1-03"]["status"] == "done" and state["S1-05"]["status"] == "ready"
    # A question raised mid-task stops that task until it is answered.
    department.claim(briefed, "S1-05", "compliance-reviewer")
    own = intake.raise_rfi(briefed, "Is the building listed?", raised_by="compliance-reviewer", blocks=["S1-05"])
    assert department.refresh(briefed)["tasks"]["S1-05"]["status"] == "awaiting_info"
    intake.answer_rfi(briefed, own["id"], "No")
    assert department.refresh(briefed)["tasks"]["S1-05"]["status"] == "ready"


def test_declined_visuals_are_skipped_not_blocked(briefed, monkeypatch):
    from archstudio import render
    monkeypatch.setattr(render, "find_blender", lambda: {"mode": "none", "path": ""})
    intake.set_answer(briefed, "outputs.visuals", "n")
    department.run(briefed)
    state = department.load_state(briefed)["tasks"]
    assert state["S2-05"]["status"] == "skipped" and "declined" in state["S2-05"]["summary"]
    assert state["S2-07"]["status"] == "done"                      # the report is not held up
    assert "render_exterior" not in (briefed / "09_reports/stage-2-concept-report.md").read_text()


# ── Climate ──────────────────────────────────────────────────────────────────

def test_epw_summary_and_sun_angles(tmp_path):
    rows = ["LOCATION,Testville,TS,FRA,SRC,000000,48.86,2.35,1.0,35.0"] + [f"HEADER{i}" for i in range(7)]
    for month in range(1, 13):
        for day in range(1, 29):
            for hour in range(1, 25):
                temp = 10 + 10 * (1 if 5 <= month <= 9 else -1)
                rows.append(",".join(["2020", str(month), str(day), str(hour), "0", "x", str(temp)] + ["0"] * 6 + ["100"] + ["0"] * 5))
    epw = tmp_path / "test.epw"
    epw.write_text("\n".join(rows))
    data = climate.parse_epw(epw)
    assert data["location"]["latitude"] == 48.86 and data["hours"] == 12 * 28 * 24
    assert data["monthly"][0]["mean_c"] == 0.0 and data["monthly"][6]["mean_c"] == 20.0
    assert data["annual"]["hdd18"] == 7 * 28 * 18 and data["annual"]["cdd26"] == 0
    sun = {r["date"][:6]: r for r in climate.sun_table(48.86)}
    assert sun["Summer"]["noon_altitude_deg"] == pytest.approx(64.6, abs=0.1)
    assert sun["Winter"]["noon_altitude_deg"] == pytest.approx(17.7, abs=0.1)
    assert sun["Equino"]["day_length_h"] == 12.0


# ── Integration registry ─────────────────────────────────────────────────────

def test_registry_covers_all_17_candidates_with_evidence():
    entries = registry.integrations()
    assert sorted(e["candidate"] for e in entries if e["candidate"]) == list(range(1, 18))
    assert all(not errs for errs in contracts.check_registry().values())
    for e in entries:
        assert e["state"] in ("working", "untested", "blocked") and e["evidence"]
        if e["repo"]:
            assert e["pinned_commit"], e["id"]
        if e["host_cost"].startswith("paid"):
            assert e["profile"] == "proprietary", e["id"]      # proprietary hosts stay optional
    text = registry.matrix_markdown()
    assert text.count("\n| ") > 30 and "SpatialLM" in text


def test_mcp_config_keeps_existing_entries(tmp_path):
    config = tmp_path / ".mcp.json"
    config.write_text(json.dumps({"mcpServers": {"blender": {"type": "stdio", "command": "mine", "args": []}}}))
    result = registry.write_mcp_config(["blender-mcp", "archlang", "autocad-mcp"], config)
    servers = json.loads(config.read_text())["mcpServers"]
    assert servers["blender"]["command"] == "mine"                    # user's entry preserved
    assert servers["archlang"]["command"] == "npx" and result["added"] == ["archlang"]
    assert result["skipped"][0]["id"] == "autocad-mcp"                # no confirmed launch line


def test_repo_mcp_json_is_secret_free_and_launchable():
    config = json.loads((REPO / ".mcp.json").read_text())
    assert "studio" in config["mcpServers"]
    blob = json.dumps(config)
    for value in secrets.load().values():
        if value:
            assert value not in blob
    assert "env" not in config["mcpServers"]["studio"]


# ── MCP server over real stdio ───────────────────────────────────────────────

def test_mcp_server_speaks_stdio_and_serves_typed_tools(briefed):
    from mcp import ClientSession, StdioServerParameters
    from mcp.client.stdio import stdio_client

    async def session():
        env = {**os.environ, "STUDIO_PROJECT": str(briefed)}
        params = StdioServerParameters(command=sys.executable, args=["-m", "archstudio.mcp_server"], env=env)
        async with stdio_client(params) as (read, write):
            async with ClientSession(read, write) as client:
                await client.initialize()
                tools = (await client.list_tools()).tools
                status = await client.call_tool("studio_status", {})
                facts = await client.call_tool("model_get", {})
                bad = await client.call_tool("task_complete", {"task_id": "S2-G", "agent": "x", "summary": "approve"})
                return tools, status, facts, bad

    tools, status, facts, bad = asyncio.run(session())
    names = {t.name for t in tools}
    assert {"studio_status", "intake_answer", "rfi_raise", "department_run", "department_next",
            "task_claim", "task_complete", "index_search", "index_register", "model_set",
            "export_ifc", "integrations_list"} <= names
    assert not any("approve" in n or "secret" in n or "credential" in n for n in names)
    assert all(t.description and t.input_schema for t in tools)
    payload = json.loads(status.content[0].text)
    assert payload["project"]["name"] == "Test house" and payload["project"]["units"] == "mm"
    assert json.loads(facts.content[0].text)["facts"]["totals"]["net_internal_area_m2"] == 20.0
    refused = json.loads(bad.content[0].text)
    assert refused["ok"] is False and "sign-off" in refused["error"]


# ── Generated agents stay in step with the department ────────────────────────

def test_agent_files_match_the_department_definition(tmp_path):
    from archstudio.agents import export_agents
    export_agents(tmp_path)
    for path in sorted((tmp_path / ".claude").rglob("*.md")) + [tmp_path / "docs" / "DEPARTMENT.md"]:
        committed = REPO / path.relative_to(tmp_path)
        assert committed.is_file(), f"run `studio agents`: {committed} is missing"
        assert committed.read_text() == path.read_text(), f"run `studio agents`: {committed} is stale"


@pytest.mark.skipif(find_blender()["mode"] == "none" or not shutil.which("ffmpeg"),
                    reason="needs Blender (or bpy) and ffmpeg")
def test_walkthrough_film_is_rendered_and_encoded(briefed):
    from archstudio import render
    result = render.render(briefed / MODEL_FILE, briefed / "06_visuals", samples=4, width=320, height=180,
                           walkthrough=4)
    assert result["frames"] == 4
    assert (briefed / "06_visuals/walkthrough.mp4").stat().st_size > 1000
    assert (briefed / "06_visuals/scene.blend").is_file() and (briefed / "06_visuals/model.glb").is_file()


# ── MCP wiring, profiles and the plan-as-code route ──────────────────────────

GARDEN_PLAN = {   # ArchLang Plan JSON for: studio 5000x4000, store 2000x4000 to its right, entry 3000x1500 below
    "version": 1, "plan": "Garden studio", "units": "mm", "walls": [],
    "walls_from_rooms": {"exterior": 200, "partition": 100},
    "rooms": [
        {"id": "studio", "label": "Studio", "uses": ["office"], "x": 0, "y": 0, "width": 5000, "height": 4000,
         "floor_polygon": [{}, {}, {}, {}]},
        {"id": "store", "label": "Store", "uses": ["storage"], "x": 5000, "y": 0, "width": 2000, "height": 4000,
         "floor_polygon": [{}, {}, {}, {}]},
        {"id": "porch", "label": "Entry", "uses": ["entry"], "x": 0, "y": 4000, "width": 3000, "height": 1500,
         "floor_polygon": [{}, {}, {}, {}]},
    ],
    "openings": [
        {"kind": "door", "id": "door_1", "x": 1500, "y": 5500, "width": 900},
        {"kind": "door", "id": "door_2", "x": 1500, "y": 4000, "width": 900},
        {"kind": "door", "id": "door_3", "x": 5000, "y": 2000, "width": 800},
        {"kind": "window", "id": "window_1", "x": 2500, "y": 0, "width": 1800},
        {"kind": "window", "id": "window_2", "x": 7000, "y": 2000, "width": 900},
    ],
}


def test_archlang_plan_becomes_a_model_with_no_overlapping_walls(tmp_path):
    from archstudio import external
    model = external.model_from_archlang(GARDEN_PLAN)
    assert validate_model(model) == []
    facts = model_facts(model)
    t = facts["totals"]
    assert t["net_internal_area_m2"] == 32.5
    assert (t["external_width_mm"], t["external_depth_mm"]) == (7400.0, 5900.0)
    assert (t["door_count"], t["window_count"]) == (3, 2)
    external_walls = [w for w in model["walls"] if w["external"]]
    assert len(external_walls) == 6 and len(model["walls"]) == 8
    # Exterior wall area on plan = outline perimeter x thickness + 4 corner squares (L-shaped outline).
    band = sum(w["length_m"] for w in facts["walls"] if w["external"]) * 0.2
    assert band == pytest.approx(25.0 * 0.2 + 4 * 0.2 * 0.2)
    assert facts["provenance_counts"] == {"designed": 19} and facts["dimensionally_reliable"]
    report = ifc.export_ifc(model, tmp_path / "garden.ifc")
    assert report["ok"] and report["counts"]["IfcWall"] == 8 and report["counts"]["IfcDoor"] == 3
    assert drawings.plan_dxf(model, tmp_path / "garden.dxf")["audit_errors"] == 0
    # One rectangular room reproduces the reference room exactly.
    single = dict(GARDEN_PLAN, rooms=GARDEN_PLAN["rooms"][:1], openings=[])
    ref = model_facts(external.model_from_archlang(single))["totals"]
    assert (ref["net_internal_area_m2"], ref["external_width_mm"], ref["external_depth_mm"]) == (20.0, 5400.0, 4400.0)
    assert ref["wall_length_m"] == 18.8
    with pytest.raises(StudioError):
        external.model_from_archlang(dict(GARDEN_PLAN, walls=[{"id": "w1"}]))


def test_mcp_profiles_and_generated_docs_are_in_step():
    for name, ids in registry.PROFILES.items():
        config = registry.config_for(ids)
        assert "studio" in config["mcpServers"]
        for tool_id in ids:
            entry = registry.integration(tool_id)
            assert entry["mcp"], tool_id
            if entry["host_cost"].startswith("paid"):
                assert name == "full", f"{tool_id} needs a paid host and must stay out of '{name}'"
    committed = json.loads((REPO / ".mcp.json").read_text())["mcpServers"]
    assert committed == registry.config_for(registry.PROFILES["minimal"])["mcpServers"]
    # A connector that needs a token is started through the studio, never with the token in the config.
    sketchup = registry.mcp_entry("sketchup-mcp2")
    assert sketchup["args"][-3:] == ["tools", "launch", "sketchup-mcp2"] and "env" not in sketchup
    assert registry.mcp_entry("pascal-editor")["command"] == "npx"      # no token needed locally
    for path, body in registry.generated_files(REPO).items():
        assert path.read_text() == body, f"run `studio tools matrix --write`: {path.name} is stale"
    assert "claude mcp add" in registry.claude_add_command("archlang")


def test_third_party_servers_never_receive_the_studios_own_secrets(monkeypatch):
    secrets.set_value("SKETCHUP_MCP_TOKEN", "token-from-sketchup")
    monkeypatch.setenv("STUDIO_OPERATOR_PIN", "11112222")
    env = secrets.child_env(registry.integration("sketchup-mcp2")["secrets"])
    assert env["SKETCHUP_MCP_TOKEN"] == "token-from-sketchup"
    assert not any(name in env for name in secrets.GENERATORS)
    assert "SKETCHUP_MCP_TOKEN" not in secrets.child_env([])


def test_registry_records_what_the_mcp_servers_did():
    by = {e["id"]: e for e in registry.integrations()}
    for tool_id in ("archlang", "ifc-lite", "mesh2cad", "build123d-mcp", "pascal-editor"):
        assert by[tool_id]["mcp_check"]["result"] == "calls-ok" and by[tool_id]["state"] == "working"
    for tool_id in ("blender-mcp", "freecad-mcp", "sketchup-mcp2", "rhinomcp"):
        # The server starting is not the host working: these stay untested.
        assert by[tool_id]["mcp_check"]["result"] == "launches" and by[tool_id]["state"] == "untested"


external_tools = pytest.mark.skipif(os.environ.get("STUDIO_TEST_EXTERNAL") != "1" or not shutil.which("npx"),
                                    reason="set STUDIO_TEST_EXTERNAL=1 to run third-party tools (downloads from npm)")


@external_tools
def test_external_archlang_mcp_and_import(project, tmp_path):
    from archstudio import external
    rows = registry.verify(["studio", "archlang"])
    assert [r["ok"] for r in rows] == [True, True] and rows[1]["tools"] >= 10
    plan = tmp_path / "plan.arch"
    plan.write_text('plan "T" {\n  units mm\n  room id=a at (0,0) size 5000x4000 uses living\n'
                    '  walls from rooms exterior 200 partition 100\n  door on a.bottom at center width 900\n}\n')
    model = external.model_from_archlang(external.archlang_plan_json(plan))
    assert model_facts(model)["totals"]["net_internal_area_m2"] == 20.0 and len(model["openings"]) == 1


@external_tools
def test_external_pascal_receives_the_model(tmp_path):
    from archstudio import external
    report = external.pascal_push(external.model_from_archlang(GARDEN_PLAN), tmp_path / "scene.json")
    assert report["ok"], report
    assert report["walls_in_pascal"] == 8 and report["openings_in_pascal"] == 5
    assert (tmp_path / "scene.json").stat().st_size > 1000


def test_options_before_the_subcommand_are_kept():
    from archstudio.cli import build_parser
    parser = build_parser()
    before = parser.parse_args(["--project", "/tmp/intended", "--json", "--yes", "dept", "run"])
    assert (before.project, before.json, before.yes) == ("/tmp/intended", True, True)
    after = parser.parse_args(["dept", "run", "--project", "/tmp/intended", "--json", "-y"])
    assert (after.project, after.json, after.yes) == ("/tmp/intended", True, True)
    neither = parser.parse_args(["dept", "run"])
    assert (neither.project, neither.json, neither.yes) == (None, False, False)
    assert parser.parse_args(["--yes", "setup"]).yes is True               # what install.sh --yes runs


def test_no_subprocess_inherits_the_studios_secrets(monkeypatch, tmp_path):
    import subprocess as sp
    from archstudio import external, render
    monkeypatch.setenv("STUDIO_OPERATOR_PIN", "11112222")
    monkeypatch.setenv("STUDIO_AUDIT_KEY", "audit-key-in-env")
    seen = []

    def fake_run(cmd, **kwargs):
        seen.append(kwargs.get("env"))
        return sp.CompletedProcess(cmd, 1, stdout="", stderr="stopped by the test")

    monkeypatch.setattr(sp, "run", fake_run)
    monkeypatch.setattr(external.shutil, "which", lambda name: "/usr/bin/npx")
    external._npx("some-package", ["--help"], tmp_path)
    monkeypatch.setattr(render, "find_blender", lambda: {"mode": "app", "path": "/usr/bin/blender"})
    with pytest.raises(StudioError):
        render.render(tmp_path / "m.json", tmp_path / "out")
    assert len(seen) == 2
    for env in seen:
        assert env is not None and not any(name in env for name in secrets.GENERATORS)
        assert "PATH" in env


def test_slabs_and_internal_glazing_are_checked(briefed):
    from archstudio import deliverables
    bad = rect_room_model()
    bad["slabs"][0]["level"] = "DOES-NOT-EXIST"
    assert any("unknown level" in p for p in validate_model(bad))
    model = rect_room_model()
    model["walls"][2]["external"] = False                                 # the windowed wall becomes a partition
    save_model(briefed, model)
    deliverables.run_solar(briefed, department.task_by_id("S2-04"))
    text = (briefed / "07_analysis/solar-study.md").read_text()
    assert "Total glazing 0.00 m²" in text


def test_issue_package_is_rebuilt_clean(briefed):
    from archstudio import deliverables
    task = department.task_by_id("S4-07")
    (briefed / "04_drawings/old-sketch.md").write_text("superseded")
    index.register(briefed, "04_drawings/old-sketch.md", actor="technical-designer", task="S4-01")
    deliverables.run_issue(briefed, task)
    assert (briefed / "10_issue/package/04_drawings/old-sketch.md").is_file()
    (briefed / "04_drawings/old-sketch.md").unlink()
    index.scan(briefed)
    deliverables.run_issue(briefed, task)
    assert not (briefed / "10_issue/package/04_drawings/old-sketch.md").exists()
    assert "old-sketch" not in (briefed / "10_issue/transmittal.md").read_text()
