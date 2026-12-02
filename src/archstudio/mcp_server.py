"""The studio's MCP server: one provider-neutral tool surface for any MCP client.

Transport is stdio only, so nothing listens on the network. Every tool takes
plain JSON-typed arguments and returns a JSON object; the same operations are
available from the `studio` command line.

Deliberately NOT exposed here:
  * stage sign-offs (`studio approve`) — a person does that with the operator PIN
  * anything that reads or prints the credentials file
"""
from __future__ import annotations

from pathlib import Path
from typing import Any

from . import __version__, audit, department, index, intake, registry
from .common import StudioError
from .geometry import drawings
from .geometry import ifc as ifc_mod
from .geometry.model import MODEL_FILE, load_model, model_facts, rect_room_model, save_model, validate_model
from .paths import find_project
from .project import create_project, load_project

INSTRUCTIONS = """\
AI Architecture Studio. Use these tools to run an architecture project as a department would.

How to work:
1. Call studio_status. If there is no project, ask the user what to call it, then project_create.
2. Call intake_status. Ask the user for missing answers in order, a few at a time, and record each
   with intake_answer. When they point to files or folders, pass the paths to intake_answer for the
   matching files.* question: the files are copied into the project and indexed.
3. Call department_run to do everything that is automatic, then department_next to see what is
   ready. Ready agent tasks with no dependency on each other may be worked in parallel, one
   subagent per role. task_claim returns the written handoff; follow it; finish with task_complete.
4. Never guess missing facts, rates, dimensions or regulations: call rfi_raise and tell the user.
5. Sign-offs belong to the user. Tell them to run `studio approve <task>`; you cannot approve.
Units are millimetres. Mark reconstructed geometry as inferred. Nothing here is a compliance check.
"""


def _project(project: str | None) -> Path:
    return find_project(project)


def _inside(project: Path, rel: str) -> str:
    target = (project / rel).resolve()
    if project.resolve() not in target.parents and target != project.resolve():
        raise StudioError(f"{rel} is outside the project folder.")
    return target.relative_to(project.resolve()).as_posix()


def build_server():
    from mcp.server.mcpserver import MCPServer

    server = MCPServer("archstudio", title="AI Architecture Studio", version=__version__,
                       instructions=INSTRUCTIONS)

    def tool(fn):
        """Register a tool and turn expected errors into a structured result."""
        import functools

        @functools.wraps(fn)
        def wrapper(*args, **kwargs):
            try:
                return fn(*args, **kwargs)
            except StudioError as exc:
                return {"ok": False, "error": str(exc)}
        return server.tool()(wrapper)

    # ── Orientation ──
    @tool
    def studio_status(project: str | None = None) -> dict[str, Any]:
        """Where things stand: studio version, active project, progress, and what is needed next."""
        try:
            p = _project(project)
        except StudioError as exc:
            return {"ok": True, "version": __version__, "project": None, "hint": str(exc)}
        rec = load_project(p)
        return {"ok": True, "version": __version__,
                "project": {"name": rec["name"], "folder": str(p), "stage": rec["stage"],
                            "units": rec["units"]["length"], "calibration": rec["scale_calibration"]["method"]},
                "intake": {k: v for k, v in intake.status(p).items() if k != "questions"},
                "next": department.next_actions(p)}

    @tool
    def project_create(name: str, folder: str | None = None, client: str = "", address: str = "",
                       country: str = "") -> dict[str, Any]:
        """Create a new project (folders, record, index, workflow) and make it the active one."""
        p = create_project(name, Path(folder) if folder else None, client=client, address=address, country=country)
        return {"ok": True, "folder": str(p), "project": load_project(p)["name"]}

    # ── Intake and RFIs ──
    @tool
    def intake_status(project: str | None = None) -> dict[str, Any]:
        """Every intake question with its answer, and which required ones are still missing."""
        return {"ok": True, **intake.status(_project(project))}

    @tool
    def intake_answer(question_id: str, value: str, project: str | None = None) -> dict[str, Any]:
        """Record the user's answer to one intake question. For files.* questions, pass one or more
        paths separated by commas; they are copied into the project and indexed."""
        p = _project(project)
        stored = intake.set_answer(p, question_id, value, actor="user-via-agent")
        return {"ok": True, "question": question_id, "stored": stored,
                "still_missing": intake.status(p)["missing_required"]}

    @tool
    def rfi_list(project: str | None = None, only_open: bool = True) -> dict[str, Any]:
        """The register of requests for information."""
        p = _project(project)
        items = intake.open_rfis(p) if only_open else intake.load_rfis(p)["items"]
        return {"ok": True, "rfis": items}

    @tool
    def rfi_raise(question: str, raised_by: str, blocks: list[str] | None = None,
                  suggestion: str = "", project: str | None = None) -> dict[str, Any]:
        """Ask the user for missing information instead of guessing. `blocks` lists task ids held up."""
        return {"ok": True, "rfi": intake.raise_rfi(_project(project), question, raised_by=raised_by,
                                                     blocks=blocks, suggestion=suggestion)}

    @tool
    def rfi_answer(rfi_id: str, answer: str, is_assumption: bool = False,
                   project: str | None = None) -> dict[str, Any]:
        """Record the answer the USER gave to an RFI. Set is_assumption only if the user explicitly
        accepted an assumption; it is then recorded as assumed, not answered."""
        return {"ok": True, "rfi": intake.answer_rfi(_project(project), rfi_id, answer,
                                                      actor="user-via-agent", assumption=is_assumption)}

    # ── Department ──
    @tool
    def department_board(project: str | None = None) -> dict[str, Any]:
        """The full board: every task with stage, wave, role, kind and status, plus progress."""
        return {"ok": True, **department.board(_project(project))}

    @tool
    def department_next(project: str | None = None) -> dict[str, Any]:
        """What can happen now: automatic tasks, agent tasks (parallelisable), and what needs the user."""
        return {"ok": True, **department.next_actions(_project(project))}

    @tool
    def department_run(project: str | None = None) -> dict[str, Any]:
        """Run every automatic task that is ready, wave after wave, and report what each produced."""
        p = _project(project)
        results = department.run(p)
        return {"ok": True, "ran": results, "next": department.next_actions(p)}

    @tool
    def task_claim(task_id: str, agent: str, project: str | None = None) -> dict[str, Any]:
        """Start an agent task. Returns the handoff: what to do, inputs, required outputs, acceptance."""
        return {"ok": True, "handoff": department.claim(_project(project), task_id, agent)}

    @tool
    def task_complete(task_id: str, agent: str, summary: str, outputs: list[str] | None = None,
                      project: str | None = None) -> dict[str, Any]:
        """Finish a task. `outputs` are project-relative paths of the files produced; they must exist.
        They are registered in the index against this task."""
        p = _project(project)
        outs = [_inside(p, o) for o in (outputs or [])] or None
        return {"ok": True, "task": department.complete(p, task_id, actor=agent, summary=summary, outputs=outs),
                "next": department.next_actions(p)}

    # ── Project index ──
    @tool
    def index_search(kind: str | None = None, discipline: str | None = None, program: str | None = None,
                     text: str | None = None, task: str | None = None, project: str | None = None) -> dict[str, Any]:
        """Find files in the project index. Filters combine. Returns id, path, kind, program, revision."""
        rows = index.query(_project(project), kind=kind, discipline=discipline, program=program, text=text, task=task)
        return {"ok": True, "count": len(rows), "files": rows}

    @tool
    def index_register(path: str, agent: str, task: str = "", title: str = "",
                       derived_from: list[str] | None = None, program: str | None = None,
                       project: str | None = None) -> dict[str, Any]:
        """Record a file you wrote inside the project: who made it, for which task, from which files."""
        p = _project(project)
        return {"ok": True, "entry": index.register(p, _inside(p, path), actor=agent, task=task, title=title,
                                                    derived_from=derived_from, program=program)}

    @tool
    def index_import(source_path: str, dest_folder: str = "01_survey/originals",
                     project: str | None = None) -> dict[str, Any]:
        """Copy a file or folder THE USER POINTED TO into the project and index it. Sources are not changed."""
        p = _project(project)
        entries = index.import_path(p, Path(source_path), _inside(p, dest_folder), actor="user-via-agent")
        return {"ok": True, "imported": [{"id": e["id"], "path": e["path"], "kind": e["kind"]} for e in entries]}

    @tool
    def index_verify(project: str | None = None) -> dict[str, Any]:
        """Re-hash every indexed file: reports missing files, changes and modified originals."""
        p = _project(project)
        return {"ok": True, "index": index.verify(p), "audit_log": audit.verify(p)}

    # ── Model and outputs ──
    @tool
    def model_get(project: str | None = None) -> dict[str, Any]:
        """The canonical building model (JSON) and the quantities derived from it."""
        model = load_model(_project(project))
        return {"ok": True, "model": model, "facts": model_facts(model)}

    @tool
    def model_set(model: dict[str, Any], agent: str, project: str | None = None) -> dict[str, Any]:
        """Replace the canonical building model. It is validated first and rejected with reasons if invalid."""
        p = _project(project)
        problems = validate_model(model)
        if problems:
            return {"ok": False, "error": "Model rejected", "problems": problems}
        save_model(p, model)
        index.register(p, MODEL_FILE, actor=agent, title="Canonical building model")
        return {"ok": True, "facts": model_facts(model)}

    @tool
    def model_create_room(width_mm: float, depth_mm: float, height_mm: float = 2700,
                          wall_thickness_mm: float = 200, name: str = "Room",
                          provenance_status: str = "inferred", source: str = "", confidence: float = 0.5,
                          project: str | None = None) -> dict[str, Any]:
        """Create a single rectangular room as the model. Use `measured` only for real measurements and
        `designed` for a proposal."""
        p = _project(project)
        model = rect_room_model(width_mm, depth_mm, height_mm, wall_thickness_mm, name=name, space_name=name,
                                status=provenance_status, source=source, confidence=confidence)
        save_model(p, model)
        index.register(p, MODEL_FILE, actor="concept-designer", title="Canonical building model")
        return {"ok": True, "facts": model_facts(model)}

    @tool
    def model_import_archlang(arch_source: str, agent: str, wall_height_mm: float = 2700,
                              project: str | None = None) -> dict[str, Any]:
        """Make an ArchLang plan (.arch source text) the building model. Write and check the plan with
        the ArchLang tools first. Covers rectangular rooms with `walls from rooms`; geometry is marked
        `designed`. Needs Node.js on this machine."""
        from . import external
        p = _project(project)
        plan_file = p / "03_model" / "plan.arch"
        plan_file.parent.mkdir(parents=True, exist_ok=True)
        plan_file.write_text(arch_source, encoding="utf-8")
        entry = index.register(p, "03_model/plan.arch", actor=agent, title="Plan as code (ArchLang)")
        model = external.model_from_archlang(external.archlang_plan_json(plan_file), height=wall_height_mm,
                                             source=entry["id"])
        save_model(p, model)
        index.register(p, MODEL_FILE, actor=agent, title="Canonical building model", derived_from=[entry["id"]])
        return {"ok": True, "facts": model_facts(model)}

    @tool
    def export_drawings(project: str | None = None) -> dict[str, Any]:
        """Write the dimensioned plan (SVG sheet and DXF) from the model and read the DXF back."""
        p = _project(project)
        rec, model = load_project(p), load_model(p)
        svg = drawings.plan_svg(model, p / "04_drawings/A-100_ground-floor-plan.svg", project_name=rec["name"],
                                true_north_deg=float(rec["coordinate_system"].get("true_north_deg") or 0.0))
        dxf = drawings.plan_dxf(model, p / "04_drawings/A-100_ground-floor-plan.dxf")
        for rel in ("04_drawings/A-100_ground-floor-plan.svg", "04_drawings/A-100_ground-floor-plan.dxf"):
            index.register(p, rel, actor="technical-designer", derived_from=[MODEL_FILE])
        return {"ok": True, "svg": svg, "dxf": dxf}

    @tool
    def export_ifc(project: str | None = None) -> dict[str, Any]:
        """Write IFC4 from the model, validate it and compare it with the model."""
        p = _project(project)
        rec = load_project(p)
        report = ifc_mod.export_ifc(load_model(p), p / "05_bim/model.ifc", project_name=rec["name"])
        index.register(p, "05_bim/model.ifc", actor="bim-coordinator", derived_from=[MODEL_FILE])
        return {"ok": report["ok"], "report": report}

    # ── Integrations ──
    @tool
    def integrations_list(state: str | None = None) -> dict[str, Any]:
        """The external tools the studio knows, with licence, host program and how far each was verified."""
        rows = [{"id": e["id"], "name": e["name"], "kind": e["kind"], "capability": e["capability"],
                 "license": e["license"], "host": e["host"], "host_cost": e["host_cost"], "state": e["state"]}
                for e in registry.integrations() if state in (None, e["state"])]
        return {"ok": True, "integrations": rows, "hosts_on_this_machine": registry.detect_hosts()}

    @tool
    def integration_detail(tool_id: str) -> dict[str, Any]:
        """Everything recorded about one integration: install, launch, evidence, notes, credentials slot."""
        return {"ok": True, "integration": registry.integration(tool_id)}

    return server


def main() -> None:
    build_server().run("stdio")


if __name__ == "__main__":
    main()
