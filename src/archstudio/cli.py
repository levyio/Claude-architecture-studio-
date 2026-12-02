"""The `studio` command line.

    studio setup      register, generate credentials, detect programs
    studio demo       build the reference room end to end
    studio start      begin your own project (asks for files and brief)
    studio dept       the department board: status, run, next, claim, complete
    studio approve    sign off a stage (operator PIN)
    studio index      the project file index
    studio intake     answer or review the brief questions
    studio rfi        requests for information
    studio model      the canonical building model
    studio secrets    the credentials file
    studio tools      integrations: list, matrix, enable, MCP config
    studio contracts  check data against the published schemas
    studio doctor     check the installation
    studio mcp        run the MCP server (stdio)
"""
from __future__ import annotations

import argparse
import getpass
import json
import sys
from pathlib import Path

from . import __version__, audit, department, index, intake, onboarding, registry, secrets, ui
from .common import StudioError, read_json
from .geometry import drawings
from .geometry import ifc as ifc_mod
from .geometry.model import MODEL_FILE, load_model, model_facts, rect_room_model, save_model, validate_model
from .paths import credentials_path, default_projects_dir, find_project, repo_root, set_active_project
from .project import create_project, load_project


def _p(args) -> Path:
    return find_project(getattr(args, "project", None))


def _print_json(data) -> None:
    print(json.dumps(data, indent=2, ensure_ascii=False, default=str))


def _events(kind: str, data: dict) -> None:
    if kind == "wave":
        mode = f"in parallel ×{len(data['tasks'])}" if len(data["tasks"]) > 1 else "sequential"
        ui.info("")
        ui.info(ui.bold(f"Wave {data['number']} · {mode}: {', '.join(data['tasks'])}"))
    elif kind == "start":
        print(f"  {ui.yellow('◐')} {data['task']}  {data['title']}  {ui.dim('[' + data['role'] + ']')}", flush=True)
    elif kind == "end":
        mark = {"done": ui.green("✓"), "skipped": ui.dim("–"), "needs_agent": ui.cyan("▶"),
                "blocked": ui.red("✗"), "failed": ui.red("✗")}.get(data["status"], "•")
        text = data.get("summary") or data.get("note") or ""
        if data["status"] in ("blocked", "failed", "needs_agent"):
            text = data.get("note") or text
        ui.info(f"  {mark} {data['task']}  {text}")


# ── setup / doctor / start / demo ────────────────────────────────────────────

def cmd_setup(args) -> int:
    tools = [t for t in (args.enable or "").split(",") if t] or None
    onboarding.setup(name=args.name, practice=args.practice, email=args.email, country=args.country,
                     units=args.units, enable_tools=tools)
    return 0


def cmd_doctor(args) -> int:
    ui.heading("Installation check")
    rows = onboarding.doctor()
    for what, ok, detail in rows:
        (ui.ok if ok else ui.warn)(f"{what}: {detail}")
    required_bad = [r for r in rows if not r[1] and "optional" not in r[2] and "Blender" not in r[0]]
    ui.info("")
    ui.info("Core is ready." if not required_bad else "Some core checks need attention (see above).")
    return 0 if not required_bad else 1


def _ensure_setup() -> None:
    if not onboarding.load_profile() or not credentials_path().exists():
        ui.info("First run: setting up.")
        onboarding.setup()


def cmd_start(args) -> int:
    _ensure_setup()
    ui.heading("New project")
    name = args.name or ui.ask("Project name", "My project") or "My project"
    folder = Path(args.path).expanduser() if args.path else None
    if folder is None and ui.interactive():
        default = default_projects_dir() / name.lower().replace(" ", "-")
        answer = ui.ask("Project folder", str(default), help_text="Where the project's files will live.")
        folder = Path(answer).expanduser() if answer else None
    project = create_project(name, folder)
    ui.ok(f"Project created: {project}")
    ui.info("Now the brief. Answer what you can; Enter skips optional questions.")
    report = intake.run_interactive(project)
    ui.info("")
    ui.info(f"Intake: {report['answered']} of {report['total']} answered.")
    department.run(project, on_event=_events)
    ui.info("")
    print(department.render_board(project))
    return 0


def cmd_demo(args) -> int:
    _ensure_setup()
    folder = Path(args.path).expanduser() if args.path else default_projects_dir() / "reference-room"
    if (folder / "studio.project.json").exists():
        project = folder
        set_active_project(project)
        ui.info(f"Using the existing demo project at {project}")
    else:
        project = create_project("Reference room", folder, client="Studio self-test",
                                 address="Synthetic reference site")
    answers = {"project.type": "new-build",
               "project.description": "Synthetic reference room with known dimensions (5000 × 4000 × 2700 mm) "
                                      "used to prove the pipeline end to end.",
               "project.address": "Synthetic reference site", "project.country": "France",
               "brief.spaces": "One room, 20 m2", "outputs.stage": args.stage,
               "site.latitude": "48.8566", "site.longitude": "2.3522"}
    for key, value in answers.items():
        if intake.answers(project).get(key) in (None, "", []):
            intake.set_answer(project, key, value, actor="demo")
    if not (project / MODEL_FILE).exists():
        save_model(project, rect_room_model())
        index.register(project, MODEL_FILE, actor="concept-designer", title="Canonical building model")
    ui.heading("Running the department")
    department.run(project, on_event=_events)
    ui.info("")
    print(department.render_board(project))
    ui.info("")
    ui.info(f"Project folder: {project}")
    ui.info(f"Open the report: {project / '09_reports/stage-2-concept-report.md'}")
    return 0


# ── project ──────────────────────────────────────────────────────────────────

def cmd_project(args) -> int:
    if args.action == "new":
        project = create_project(args.name, Path(args.path).expanduser() if args.path else None,
                                 client=args.client or "", address=args.address or "")
        ui.ok(f"Project created: {project}")
    elif args.action == "use":
        project = find_project(args.name)
        set_active_project(project)
        ui.ok(f"Active project: {project}")
    else:
        project = _p(args)
        rec = load_project(project)
        if args.json:
            _print_json(rec)
        else:
            ui.heading(rec["name"])
            ui.info(f"Folder:      {project}")
            ui.info(f"Stage:       {rec['stage']}")
            ui.info(f"Units:       {rec['units']['length']} ({rec['units']['system']})")
            ui.info(f"Calibration: {rec['scale_calibration']['method']} {rec['scale_calibration']['reference']}")
            ui.info(f"Files:       {index.summary(project)['files']} indexed")
    return 0


# ── intake / rfi ─────────────────────────────────────────────────────────────

def cmd_intake(args) -> int:
    project = _p(args)
    if args.list:
        for q in intake.questions():
            req = "required" if q.get("required") else "optional"
            ui.info(f"{q['id']:<30} {req:<9} {q['prompt']}")
        return 0
    if args.answers:
        for key, value in (read_json(Path(args.answers)) or {}).items():
            intake.set_answer(project, key, value)
    for pair in args.set or []:
        if "=" not in pair:
            raise StudioError(f"--set expects question.id=value (got {pair!r})")
        key, _, value = pair.partition("=")
        intake.set_answer(project, key.strip(), value.strip())
    if not (args.answers or args.set or args.status) and ui.interactive():
        intake.run_interactive(project, only_missing=not args.all)
    intake.sync_rfis(project)
    st = intake.status(project)
    if args.json:
        _print_json(st)
        return 0
    ui.heading(f"Intake — {st['answered']} of {st['total']} answered")
    for q in st["questions"]:
        mark = ui.green("✓") if q["answered"] else (ui.yellow("?") if q["required"] else ui.dim("·"))
        value = q["value"] if q["answered"] else ("REQUIRED — not answered" if q["required"] else "")
        ui.info(f" {mark} {q['id']:<30} {str(value)[:70]}")
    if st["missing_required"]:
        ui.info("")
        ui.warn("Still needed: " + ", ".join(st["missing_required"]))
        ui.info("  Answer with: studio intake   or   studio intake --set project.type=new-build")
    return 0


def cmd_rfi(args) -> int:
    project = _p(args)
    if args.action == "answer":
        item = intake.answer_rfi(project, args.id, args.text, assumption=args.assume)
        ui.ok(f"{item['id']} {item['status']}.")
        department.refresh(project)
    elif args.action == "raise":
        item = intake.raise_rfi(project, args.text or args.id, raised_by="user", blocks=args.blocks or [])
        ui.ok(f"{item['id']} raised.")
    else:
        items = intake.load_rfis(project)["items"]
        if args.json:
            _print_json(items)
        elif not items:
            ui.info("No requests for information.")
        for i in ([] if args.json else items):
            mark = {"open": ui.yellow("open    "), "answered": ui.green("answered"), "assumed": ui.cyan("assumed ")}[i["status"]]
            ui.info(f"{i['id']}  {mark}  {i['question']}" + (f"  → {i['answer']}" if i["answer"] else "")
                    + (ui.dim(f"  (blocks {', '.join(i['blocks'])})") if i["blocks"] and i["status"] == "open" else ""))
    return 0


# ── department ───────────────────────────────────────────────────────────────

def cmd_dept(args) -> int:
    if args.action == "roles":
        for r in department.spec()["roles"]:
            ui.info(f"{ui.bold(r['name'])} — {r['purpose']}")
            ui.info(ui.dim(f"    tools: {', '.join(r['tools'])}"))
        return 0
    project = _p(args)
    if args.action == "run":
        results = department.run(project, on_event=None if args.json else _events)
        if args.json:
            _print_json({"ran": results, "next": department.next_actions(project)})
        else:
            if not results:
                ui.info("Nothing automatic is ready right now.")
            ui.info("")
            print(department.render_board(project))
    elif args.action == "next":
        nxt = department.next_actions(project)
        if args.json:
            _print_json(nxt)
        else:
            ui.heading("What can happen now")
            ui.info(f"Automatic: {', '.join(nxt['auto']) or 'none'}" + ("   → studio dept run" if nxt["auto"] else ""))
            if nxt["agent"]:
                ui.info("For agents" + (" (these can run in parallel):" if len(nxt["agent"]) > 1 else ":"))
                for a in nxt["agent"]:
                    ui.info(f"  {a['task']}  {a['title']}  [{a['role']}]")
            if nxt["in_progress"]:
                ui.info(f"In progress: {', '.join(nxt['in_progress'])}")
            for r in nxt["needs_user"]["answers"]:
                ui.info(f"Your answer: {r['rfi']}  {r['question']}")
            for g in nxt["needs_user"]["approvals"]:
                ui.info(f"Your sign-off: studio approve {g}")
    elif args.action == "reopen":
        reset = department.reopen(project, args.task, reason=args.summary or "rework", actor=args.agent)
        ui.ok(f"{args.task.upper()} reopened." + (f" Also waiting again: {', '.join(reset)}." if reset else ""))
        print(department.render_board(project))
    elif args.action == "resubmit":
        department.resubmit(project, args.task, summary=args.summary or "", actor=args.agent)
        ui.ok(f"{args.task.upper()} resubmitted for sign-off.")
        department.run(project, on_event=_events)
        print(department.render_board(project))
    elif args.action == "claim":
        doc = department.claim(project, args.task, args.agent)
        _print_json(doc)
    elif args.action == "handoff":
        _print_json(department.handoff(project, args.task))
    elif args.action == "complete":
        outs = [o for o in (args.outputs or "").split(",") if o] or None
        department.complete(project, args.task, actor=args.agent, summary=args.summary or "Completed",
                            outputs=outs, skipped=args.skip)
        ui.ok(f"{args.task.upper()} closed.")
        print(department.render_board(project))
    elif args.json:
        _print_json(department.board(project))
    elif args.md:
        print(department.board_markdown(project))
    else:
        print(department.render_board(project))
    return 0


def cmd_approve(args) -> int:
    project = _p(args)
    pin = args.pin
    if not pin:
        if not ui.interactive():
            raise StudioError("Sign-off needs the operator PIN: run this in a terminal, or pass --pin.")
        task = department.task_by_id(args.task)
        ui.info(f"Signing off {task['id']} · {task['title']} for {load_project(project)['name']}.")
        pin = getpass.getpass("Operator PIN: ")
    returned = args.return_comment is not None
    department.approve(project, args.task, pin, approved=not returned,
                       comment=args.return_comment if returned else (args.comment or ""))
    ui.ok(f"{args.task.upper()} " + ("returned with comments." if returned else "approved."))
    if returned:
        ui.info("Nothing was rerun. Rework what the comments ask for, then resubmit:")
        ui.info("  studio dept reopen <task> --summary \"why\"     # for each task that has to be redone")
        ui.info(f"  studio dept resubmit {args.task.upper()} --summary \"what changed\"")
    else:
        department.run(project, on_event=_events)
    ui.info("")
    print(department.render_board(project))
    return 0


# ── index ────────────────────────────────────────────────────────────────────

def cmd_index(args) -> int:
    project = _p(args)
    if args.action == "scan":
        result = index.scan(project)
        ui.ok(f"{len(result['added'])} added, {len(result['changed'])} changed, {len(result['missing'])} missing.")
        for rel in result["originals_modified"]:
            ui.fail(f"ORIGINAL MODIFIED: {rel}")
    elif args.action == "add":
        for src in args.paths:
            for entry in index.import_path(project, Path(src), args.to):
                ui.ok(f"{entry['id']}  {entry['path']}  ({entry['kind']})")
    elif args.action == "verify":
        result = index.verify(project)
        chain = audit.verify(project)
        if args.json:
            _print_json({"index": result, "audit": chain})
        else:
            (ui.ok if result["ok"] else ui.warn)(f"Index: {result['files']} file(s), {len(result['problems'])} problem(s), "
                                                 f"{len(result['unindexed'])} not yet indexed.")
            for pr in result["problems"]:
                ui.info(f"  {pr['id']} {pr['path']}: {pr['problem']}")
            (ui.ok if chain["ok"] else ui.fail)(f"Audit log: {chain['events']} event(s), {chain['signed']} signed"
                                                + ("" if chain["ok"] else "; " + "; ".join(chain["problems"][:3])))
        return 0 if result["ok"] and chain["ok"] else 1
    elif args.action == "show":
        _print_json(index.find(project, args.paths[0]))
    elif args.action == "export":
        print(index.export_register(project, "csv" if args.csv else "md"), end="")
    elif args.action == "summary":
        _print_json(index.summary(project))
    else:
        rows = index.query(project, kind=args.kind, discipline=args.discipline, program=args.program,
                           state=args.state, text=args.text, task=args.task)
        if args.json:
            _print_json(rows)
            return 0
        s = index.summary(project)
        ui.heading(f"Project index — {s['files']} file(s)")
        ui.info(ui.dim("By discipline: " + ", ".join(f"{k} {v}" for k, v in s["by_discipline"].items())))
        ui.info(ui.dim("By program:    " + ", ".join(f"{k} {v}" for k, v in s["by_program"].items())))
        ui.info("")
        ui.info(f"{'ID':<7} {'Rev':<4} {'State':<10} {'Kind':<13} {'Program':<12} {'Task':<6} Path")
        for e in rows:
            ui.info(f"{e['id']:<7} {e['revision']:<4} {e['state']:<10} {e['kind']:<13} {e['program'][:11]:<12} "
                    f"{e.get('task', ''):<6} {e['path']}")
    return 0


# ── model / export ───────────────────────────────────────────────────────────

def cmd_model(args) -> int:
    project = _p(args)
    if args.action == "room":
        model = rect_room_model(args.width, args.depth, args.height, args.thickness, name=args.name,
                                space_name=args.name, status=args.status, source=args.source or "",
                                confidence=args.confidence)
        save_model(project, model)
        index.register(project, MODEL_FILE, actor="concept-designer", title="Canonical building model")
        ui.ok(f"Model written: {MODEL_FILE}")
    if args.action == "import-arch":
        from . import external
        if not args.file:
            raise StudioError("usage: studio model import-arch PLAN.arch [--height 2700]")
        src = Path(args.file).expanduser()
        if not src.is_file():
            raise StudioError(f"File not found: {src}")
        dest = project / "03_model" / src.name
        if src.resolve() != dest.resolve():
            dest.write_bytes(src.read_bytes())
        entry = index.register(project, f"03_model/{src.name}", actor="concept-designer", title="Plan as code (ArchLang)")
        model = external.model_from_archlang(external.archlang_plan_json(dest), height=args.height, source=entry["id"])
        save_model(project, model)
        index.register(project, MODEL_FILE, actor="concept-designer", title="Canonical building model",
                       derived_from=[entry["id"]])
        ui.ok(f"Imported {src.name}: {len(model['spaces'])} room(s), {len(model['walls'])} wall(s), "
              f"{len(model['openings'])} opening(s). Geometry marked 'designed'.")
    model = load_model(project)
    problems = validate_model(model)
    if args.json:
        _print_json({"problems": problems, "facts": model_facts(model)})
        return 0 if not problems else 1
    if problems:
        for pr in problems:
            ui.fail(pr)
        return 1
    facts = model_facts(model)
    ui.ok(f"Model valid: {facts['totals']['net_internal_area_m2']} m² net, "
          f"{facts['totals']['external_width_mm']:.0f} × {facts['totals']['external_depth_mm']:.0f} mm external.")
    ui.info("Geometry status: " + ", ".join(f"{v} {k}" for k, v in facts["provenance_counts"].items()))
    if not facts["dimensionally_reliable"]:
        ui.warn("Contains inferred geometry: dimensions are estimates until measured.")
    return 0


def cmd_export(args) -> int:
    project = _p(args)
    rec, model = load_project(project), load_model(project)
    if args.what in ("plans", "all"):
        svg = drawings.plan_svg(model, project / "04_drawings/A-100_ground-floor-plan.svg", project_name=rec["name"],
                                true_north_deg=float(rec["coordinate_system"].get("true_north_deg") or 0.0))
        dxf = drawings.plan_dxf(model, project / "04_drawings/A-100_ground-floor-plan.dxf")
        ui.ok(f"Plan sheet {svg['scale']} and DXF ({dxf['dimensions']} dimensions, audit errors {dxf['audit_errors']}).")
    if args.what in ("ifc", "all"):
        report = ifc_mod.export_ifc(model, project / "05_bim/model.ifc", project_name=rec["name"])
        (ui.ok if report["ok"] else ui.fail)(f"IFC4: {report['counts']} validation issues {len(report['validation_issues'])}.")
    if args.what in ("render", "all"):
        from . import render
        result = render.render(project / MODEL_FILE, project / "06_visuals", walkthrough=args.walkthrough)
        ui.ok(f"Rendered with Blender {result['blender']}.")
    if args.what == "pascal":
        from . import external
        report = external.pascal_push(model, project / "03_model/pascal-scene.json")
        from .common import write_json
        write_json(project / "03_model/pascal-check.json", report)
        (ui.ok if report["ok"] else ui.fail)(
            f"Pascal: {report['walls_in_pascal']}/{report['walls_sent']} walls and "
            f"{report['openings_in_pascal']}/{report['openings_sent']} openings read back; "
            + ("lengths match." if report["ok"] else "; ".join(report["problems"][:3]) or "lengths differ."))
        for rel in ("03_model/pascal-scene.json", "03_model/pascal-check.json"):
            index.register(project, rel, actor="bim-coordinator", derived_from=[MODEL_FILE], program="Pascal")
        return 0 if report["ok"] else 1
    index.scan(project)
    return 0


# ── secrets ──────────────────────────────────────────────────────────────────

def cmd_secrets(args) -> int:
    if args.action == "path":
        print(credentials_path())
    elif args.action == "list":
        values = secrets.load()
        ok, detail = secrets.permissions_ok()
        ui.heading("Credentials")
        (ui.ok if ok else ui.warn)(f"{credentials_path()}  [{detail}]")
        ui.info("")
        for spec in secrets.SPECS:
            ui.info(f"{spec.name:<26} {spec.kind:<10} {secrets.mask(values.get(spec.name, '')):<16} {ui.dim(spec.used_by)}")
        for key in sorted(set(values) - set(secrets.SPEC_BY_NAME)):
            ui.info(f"{key:<26} {'yours':<10} {secrets.mask(values[key])}")
    elif args.action == "show":
        value = secrets.load().get(args.name.upper())
        if value is None:
            raise StudioError(f"{args.name} is not in the credentials file.")
        print(value)
    elif args.action == "set":
        value = args.value
        if value is None:
            if not ui.interactive():
                raise StudioError("Pass --value, or run in a terminal to be prompted.")
            value = getpass.getpass(f"New value for {args.name.upper()}: ")
        secrets.set_value(args.name.upper(), value)
        ui.ok(f"{args.name.upper()} updated.")
    elif args.action == "rotate":
        secrets.rotate(args.name)
        ui.ok(f"{args.name.upper()} replaced with a new random value.")
        if args.name.upper() == "STUDIO_AUDIT_KEY":
            ui.warn("Audit entries signed with the old key will no longer verify as signed by this install.")
    elif args.action in ("export", "import"):
        passphrase = args.passphrase or secrets.get("STUDIO_BACKUP_PASSPHRASE")
        if args.ask or not passphrase:
            passphrase = getpass.getpass("Backup passphrase: ")
        if args.action == "export":
            dest = secrets.export_encrypted(Path(args.name).expanduser(), passphrase)
            ui.ok(f"Encrypted backup written: {dest}")
            ui.info("  It opens with the passphrase you used. If that was STUDIO_BACKUP_PASSPHRASE, note it "
                    "somewhere else too: it is inside the file you just backed up.")
        else:
            secrets.import_encrypted(Path(args.name).expanduser(), passphrase)
            ui.ok("Credentials restored from backup.")
    return 0


# ── tools ────────────────────────────────────────────────────────────────────

def cmd_tools(args) -> int:
    if args.action == "show":
        _print_json(registry.integration(args.ids[0]))
    elif args.action == "matrix":
        text = registry.matrix_markdown()
        if args.write:
            for target, body in registry.generated_files(repo_root()).items():
                target.parent.mkdir(exist_ok=True)
                target.write_text(body, encoding="utf-8")
                ui.ok(f"Wrote {target}")
        else:
            print(text)
    elif args.action == "verify":
        rows = registry.verify(args.ids or None)
        if args.json:
            _print_json(rows)
            return 0 if all(r["ok"] for r in rows) else 1
        ui.heading("Starting each MCP server and listing its tools")
        for r in rows:
            if r["ok"]:
                needs = f"  (needs {r['host']})" if r["host"] else ""
                ui.ok(f"{r['id']:<16} {r['tools']:>3} tools  {r['server']} {r['version']}{ui.dim(needs)}")
            else:
                ui.fail(f"{r['id']:<16} {r['detail']}")
        ui.info("")
        ui.info("A server that starts still needs its host program open before its tools do anything.")
        return 0 if all(r["ok"] for r in rows) else 1
    elif args.action in ("enable", "disable"):
        profile = onboarding.load_profile()
        current = set(profile.get("enabled_tools", []))
        for tool_id in args.ids:
            registry.integration(tool_id)
        current = current | set(args.ids) if args.action == "enable" else current - set(args.ids)
        profile["enabled_tools"] = sorted(current)
        onboarding.save_profile(profile)
        ui.ok("Enabled tools: " + (", ".join(profile["enabled_tools"]) or "none"))
    elif args.action == "mcp-config":
        if args.profile:
            args.ids = registry.PROFILES[args.profile] + [i for i in args.ids if i not in registry.PROFILES[args.profile]]
        if not args.ids:
            raise StudioError("Name integrations or pass --profile minimal|free|full.")
        if args.write:
            result = registry.write_mcp_config(args.ids)
            ui.ok(f"{result['path']}: added {result['added'] or 'nothing'}; kept {result['already_present'] or 'nothing'}.")
            for s in result["skipped"]:
                ui.warn(f"{s['id']}: {s['why']}")
        else:
            _print_json(registry.config_for(args.ids))
    elif args.action == "launch":
        return registry.launch(args.ids[0], args.extra or [])
    else:
        hosts = registry.detect_hosts()
        enabled = set(onboarding.load_profile().get("enabled_tools", []))
        if args.json:
            _print_json({"integrations": registry.integrations(), "hosts": hosts})
            return 0
        ui.heading("Integrations")
        paint = {"working": ui.green, "untested": ui.yellow, "blocked": ui.red}
        for e in registry.integrations():
            n = f"#{e['candidate']:<2}" if e["candidate"] else "   "
            host = e["host"] or "no host app"
            on = ui.green(" on") if e["id"] in enabled else ""
            state = paint[e["state"]](e["state"].ljust(9))
            ui.info(f"{n} {e['id']:<16} {state} {e['kind'][:28]:<28} {ui.dim(host[:40])}{on}")
        ui.info("")
        ui.info("Details: studio tools show <id>     Full matrix: docs/INTEGRATIONS.md")
    return 0


def cmd_agents(args) -> int:
    from .agents import export_agents
    written = export_agents(repo_root())
    ui.ok(f"Wrote {len(written)} file(s) under .claude/")
    return 0


def cmd_audit(args) -> int:
    project = _p(args)
    if args.action == "verify":
        result = audit.verify(project)
        (ui.ok if result["ok"] else ui.fail)(f"{result['events']} event(s), {result['signed']} signed. "
                                             + ("Chain intact." if result["ok"] else "; ".join(result["problems"])))
        return 0 if result["ok"] else 1
    for e in audit.read(project, limit=args.limit):
        ui.info(f"{e['ts']}  {e['actor']:<22} {e['event']:<22} {json.dumps(e['data'], ensure_ascii=False)[:90]}")
    return 0


def cmd_contracts(args) -> int:
    from . import contracts
    report = contracts.check_registry()
    try:
        report.update(contracts.check_project(_p(args)))
    except StudioError:
        pass
    bad = {k: v for k, v in report.items() if v}
    if args.json:
        _print_json(report)
    else:
        for name, errs in report.items():
            (ui.fail if errs else ui.ok)(f"{name}" + ("" if not errs else ": " + "; ".join(errs[:3])))
        ui.info("")
        ui.info(f"{len(report) - len(bad)} of {len(report)} documents conform to their schema.")
    return 0 if not bad else 1


def cmd_mcp(args) -> int:
    from .mcp_server import main as serve
    serve()
    return 0


# ── parser ───────────────────────────────────────────────────────────────────

def build_parser() -> argparse.ArgumentParser:
    def shared(default_free: bool) -> argparse.ArgumentParser:
        # The same three options work before or after the subcommand. On the subcommand they
        # carry no default, so an option given before it is not overwritten by an absent one after.
        extra = {"default": argparse.SUPPRESS} if default_free else {}
        group = argparse.ArgumentParser(add_help=False)
        group.add_argument("--project", help="project folder (default: current folder, then the last one used)",
                           **({} if not default_free else extra))
        group.add_argument("--json", action="store_true", help="machine-readable output", **extra)
        group.add_argument("-y", "--yes", action="store_true", help="never prompt; take defaults", **extra)
        return group

    common = shared(default_free=True)
    parser = argparse.ArgumentParser(prog="studio", description=__doc__,
                                     formatter_class=argparse.RawDescriptionHelpFormatter,
                                     parents=[shared(default_free=False)])
    parser.add_argument("--version", action="version", version=f"studio {__version__}")
    sub = parser.add_subparsers(dest="command")

    def add(name, fn, help_):
        sp = sub.add_parser(name, help=help_, parents=[common])
        sp.set_defaults(fn=fn)
        return sp

    s = add("setup", cmd_setup, "register, generate credentials, detect programs")
    for flag in ("name", "practice", "email", "country"):
        s.add_argument(f"--{flag}")
    s.add_argument("--units", choices=["metric", "imperial"])
    s.add_argument("--enable", help="comma-separated optional tools to switch on (archlang,ifc-lite)")
    add("doctor", cmd_doctor, "check the installation")
    s = add("start", cmd_start, "begin your own project")
    s.add_argument("name", nargs="?")
    s.add_argument("--path")
    s = add("demo", cmd_demo, "build the reference room end to end")
    s.add_argument("--path")
    s.add_argument("--stage", default="concept", choices=["concept", "developed", "technical"])

    s = add("project", cmd_project, "create, select or show a project")
    s.add_argument("action", nargs="?", default="show", choices=["new", "use", "show"])
    s.add_argument("name", nargs="?")
    s.add_argument("--path"); s.add_argument("--client"); s.add_argument("--address")

    s = add("intake", cmd_intake, "answer or review the brief questions")
    s.add_argument("--list", action="store_true"); s.add_argument("--status", action="store_true")
    s.add_argument("--all", action="store_true", help="ask every question again")
    s.add_argument("--set", action="append", metavar="ID=VALUE"); s.add_argument("--answers", metavar="FILE.json")

    s = add("rfi", cmd_rfi, "requests for information")
    s.add_argument("action", nargs="?", default="list", choices=["list", "answer", "raise"])
    s.add_argument("id", nargs="?"); s.add_argument("text", nargs="?")
    s.add_argument("--assume", action="store_true", help="record as an accepted assumption")
    s.add_argument("--blocks", nargs="*")

    s = add("dept", cmd_dept, "the department board")
    s.add_argument("action", nargs="?", default="status",
                   choices=["status", "run", "next", "claim", "complete", "handoff", "roles", "reopen", "resubmit"])
    s.add_argument("task", nargs="?")
    s.add_argument("--agent", default="agent"); s.add_argument("--summary"); s.add_argument("--outputs")
    s.add_argument("--skip", action="store_true"); s.add_argument("--md", action="store_true")

    s = add("approve", cmd_approve, "sign off a stage (operator PIN)")
    s.add_argument("task"); s.add_argument("--pin"); s.add_argument("--comment")
    s.add_argument("--return", dest="return_comment", metavar="COMMENT", help="send back with comments")

    s = add("index", cmd_index, "the project file index")
    s.add_argument("action", nargs="?", default="list",
                   choices=["list", "scan", "add", "verify", "show", "export", "summary"])
    s.add_argument("paths", nargs="*")
    s.add_argument("--to", default="01_survey/originals"); s.add_argument("--csv", action="store_true")
    for flag in ("kind", "discipline", "program", "state", "text", "task"):
        s.add_argument(f"--{flag}")

    s = add("model", cmd_model, "the canonical building model")
    s.add_argument("action", nargs="?", default="check", choices=["check", "room", "facts", "import-arch"])
    s.add_argument("file", nargs="?", help="a .arch plan, for import-arch")
    s.add_argument("--width", type=float, default=5000); s.add_argument("--depth", type=float, default=4000)
    s.add_argument("--height", type=float, default=2700); s.add_argument("--thickness", type=float, default=200)
    s.add_argument("--name", default="Room"); s.add_argument("--source")
    s.add_argument("--status", default="inferred", choices=["measured", "inferred", "approved", "synthetic"])
    s.add_argument("--confidence", type=float, default=0.5)

    s = add("export", cmd_export, "write plans, IFC or renders from the model")
    s.add_argument("what", choices=["plans", "ifc", "render", "all", "pascal"]); s.add_argument("--walkthrough", type=int, default=0)

    s = add("secrets", cmd_secrets, "the credentials file")
    s.add_argument("action", nargs="?", default="list",
                   choices=["list", "path", "show", "set", "rotate", "export", "import"])
    s.add_argument("name", nargs="?"); s.add_argument("--value"); s.add_argument("--passphrase")
    s.add_argument("--ask", action="store_true", help="prompt for the backup passphrase")

    s = add("tools", cmd_tools, "integrations")
    s.add_argument("action", nargs="?", default="list",
                   choices=["list", "show", "matrix", "enable", "disable", "mcp-config", "launch", "verify"])
    s.add_argument("ids", nargs="*"); s.add_argument("--write", action="store_true")
    s.add_argument("--profile", choices=["minimal", "free", "full"])
    s.add_argument("--extra", nargs=argparse.REMAINDER)

    add("agents", cmd_agents, "regenerate .claude/agents and commands from the department definition")
    s = add("audit", cmd_audit, "the project audit log")
    s.add_argument("action", nargs="?", default="show", choices=["show", "verify"])
    s.add_argument("--limit", type=int, default=30)
    add("contracts", cmd_contracts, "check project data and the registry against the JSON Schemas")
    add("mcp", cmd_mcp, "run the MCP server (stdio)")
    return parser


def main(argv: list[str] | None = None) -> int:
    parser = build_parser()
    args = parser.parse_args(argv)
    if getattr(args, "yes", False):
        ui.set_noninteractive(True)
    if not getattr(args, "fn", None):
        parser.print_help()
        return 0
    if args.command == "secrets" and args.action not in ("list", "path") and not args.name:
        parser.error(f"`studio secrets {args.action}` needs a name (or a file for export/import)")
    if args.command == "rfi" and args.action == "answer" and not (args.id and args.text):
        parser.error('usage: studio rfi answer RFI-001 "the answer"')
    if args.command == "rfi" and args.action == "raise" and not (args.text or args.id):
        parser.error('usage: studio rfi raise "the question"')
    if args.command == "dept" and args.action in ("claim", "complete", "handoff", "reopen", "resubmit") and not args.task:
        parser.error(f"`studio dept {args.action}` needs a task id")
    if args.command == "tools" and args.action in ("show", "enable", "disable", "launch") and not args.ids:
        parser.error(f"`studio tools {args.action}` needs at least one integration id")
    if args.command == "index" and args.action in ("add", "show") and not args.paths:
        parser.error(f"`studio index {args.action}` needs a path or id")
    if args.command == "project" and args.action in ("new", "use") and not args.name:
        parser.error(f"`studio project {args.action}` needs a name or folder")
    try:
        return int(args.fn(args) or 0)
    except StudioError as exc:
        ui.fail(str(exc))
        return 2
    except KeyboardInterrupt:
        print()
        return 130
    except BrokenPipeError:
        # Output was piped into something that stopped reading (`| head`). Not an error.
        import os
        try:
            sys.stdout.flush()
        except BrokenPipeError:
            pass
        os.dup2(os.open(os.devnull, os.O_WRONLY), sys.stdout.fileno())
        return 0


if __name__ == "__main__":
    sys.exit(main())
