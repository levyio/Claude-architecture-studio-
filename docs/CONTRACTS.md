# Protocols and contracts

The rules every tool, agent and person in the studio works to. Protocols are conventions; contracts are data shapes with a JSON Schema you can validate against.

```sh
studio contracts     # checks the active project and the integration registry against the schemas
```

## Protocols

### P1 · Units and axes

- Length is **millimetres** in the model, in drawings and at every tool boundary. Areas are m², volumes m³, angles degrees.
- Axes are right-handed: **+X east, +Y north, +Z up**. Drawing "up" is north unless `coordinate_system.true_north_deg` says otherwise (degrees clockwise).
- The local origin is recorded in words in the project record. Georeferencing (an EPSG code and a site origin) is added when the site is known; until then the project is local.
- Adapters convert at the edge. ArchLang's Y axis points down; Blender works in metres. Neither leaks into the model.

### P2 · Provenance of geometry

Every element carries `provenance.status`:

| Status | Meaning | May be dimensioned from? |
| --- | --- | --- |
| `measured` | From a survey, scan or tape, with the source recorded | yes |
| `approved` | A person has confirmed it | yes |
| `designed` | Proposed geometry authored as part of the design | yes: the dimensions are the design intent |
| `synthetic` | Generated reference or test geometry | yes, as test data |
| `inferred` | Estimated, for example from photographs | **no** |

A single photograph cannot give accurate dimensions. Anything reconstructed from imagery starts as `inferred` with a confidence below 1 and stays that way until a real measurement is recorded (`survey.reference_dimension`) or a person approves it. Drawings containing inferred geometry print a red warning in the title block.

### P3 · Originals are preserved

Files the user points to are **copied** into `01_survey/originals/`. The source is never touched, and the copy is never modified: its hash is recorded and `studio index verify` reports `ORIGINAL MODIFIED` if it changes. A scan never accepts a changed original as the new baseline. A folder is imported as one bundle that keeps its internal structure, so files that reference each other still do. Everything derived goes in `01_survey/derived/` or a later folder with `derived_from` pointing back.

### P4 · File register

Every file in a project is in the index with a stable id (`F-0001`), its SHA-256, kind, owning program, discipline, stage, revision, state, the task that produced it and the files it was derived from. States follow the ISO 19650 common data environment: `WIP → SHARED → PUBLISHED → ARCHIVED`. Revisions are `P01`, `P02`… and are bumped automatically when a working file changes. A file that is renamed or moved inside the project keeps its id, task, state and revision: the next scan matches it by content. Issued file names can follow `Project-Originator-Volume-Level-Type-Role-Number` (`index.suggest_name`).

### P5 · Exchange formats

| Purpose | Format | Written by |
| --- | --- | --- |
| Building model between programs | IFC4 (`.ifc`) | studio (IfcOpenShell) |
| 2D drawings | DXF R2018, AIA-style layers (`A-WALL`, `A-DOOR`, `A-GLAZ`, `A-ANNO-DIMS` …) | studio (ezdxf) |
| Sheets | SVG at a stated scale on an ISO sheet | studio |
| Visual model | glTF (`.glb`), `.blend` | Blender |
| Schedules and quantities | CSV | studio |
| Documents | Markdown | studio, agents |
| Model requirements and issues | IDS, BCF | ifc-lite, Bonsai (not yet produced by the studio) |
| Weather | EPW | supplied by the user |

Native files (`.blend`, `.FCStd`, `.skp`, `.rvt`, `.3dm`, `.dwg`) are indexed with their program but are never the only copy of a design decision: the canonical model and IFC are.

### P6 · Missing information

When something needed is not known, the response is an RFI, not an assumption. An RFI records the question, who raised it and which tasks it blocks. A blocked task cannot start, be claimed or be completed while the RFI is open, and work already under way stops until it is answered. A person answers it, or explicitly accepts an assumption, which is then recorded as `assumed` rather than `answered`. Rates, regulations and dimensions are never invented.

### P7 · Approvals

| Action | Who can do it |
| --- | --- |
| Close a stage sign-off (`S2-G`, `S3-G`, `S4-G`) | A person, with the operator PIN |
| Run arbitrary code inside a host program (for example Blender MCP's Python execution) | The agent, after the MCP client's approval prompt |
| Send project data over the network (terrain services, cloud renders, hosted editors) | The agent, after the user agrees |
| Switch on tools that download packages at run time | The user: `studio tools enable` |

Every approval and rejection is written to the audit log. A stage that is returned is held: rerunning the automatic tasks does not reopen it. The tasks that need rework are reopened, redone, and the stage is resubmitted with a note of what changed.

### P8 · Review before a stage closes

A stage report and an independent review both have to exist before a sign-off opens. The reviewer checks consistency between files (model, IFC, DXF, index, audit log), not design quality and not regulations.

### P9 · Professional responsibility

The studio produces design information. It does not certify it. Structural design, fire safety, accessibility and regulatory compliance need a qualified professional. Compliance tasks produce registers and checklists for that person; they never state that something complies.

### P10 · Concurrent work

Several agents may work on one project at the same time. Every change to the index, workflow state, RFI register and audit log is made under a per-project lock (`_studio/.lock`), so one agent's update cannot overwrite another's. The lock is held only for the bookkeeping, never while rendering or exporting. Two agents must still not edit the same design file at once: the department gives each task its own outputs for that reason.

## Contracts

Schemas are in [`src/archstudio/data/schemas/`](../src/archstudio/data/schemas).

| Contract | File in a project | Schema | What it fixes |
| --- | --- | --- | --- |
| Project record | `studio.project.json` | `project.schema.json` | Units, axes, origin, true north, CRS, scale calibration, stage, brief |
| Building model | `03_model/building.model.json` | `building-model.schema.json` | Levels, spaces, walls, openings, slabs; ids; provenance |
| Project index | `_studio/index.json` | `index.schema.json` | One entry per file: id, hash, kind, program, state, revision, lineage |
| Task handoff | `_studio/handoffs/<task>.json` | `handoff.schema.json` | What an agent is asked to do, with inputs, outputs and acceptance |
| RFI register | `_studio/rfi.json` | `rfi.schema.json` | Questions, what they block, answers or assumptions |
| Workflow state | `_studio/workflow.json` | `workflow.schema.json` | Status of every department task |
| Integration entry | `data/integrations.json` | `integration.schema.json` | Licence, host, platforms, launch, state and evidence for each tool |

The audit log (`_studio/audit.jsonl`) is one JSON object per line: `ts`, `event`, `actor`, `data`, `prev` (SHA-256 of the previous line) and `sig` (HMAC-SHA256 with the install's audit key). `studio audit verify` checks the chain.

### The building model, briefly

```json
{
  "schema_version": "1.0",
  "units": {"length": "mm", "angle": "deg"},
  "levels":   [{"id": "L00", "name": "Ground floor", "elevation": 0, "height": 2700}],
  "spaces":   [{"id": "SP-001", "name": "Room", "level": "L00",
                "polygon": [[0,0],[5000,0],[5000,4000],[0,4000]],
                "provenance": {"status": "measured", "source": "F-0007", "confidence": 0.95}}],
  "walls":    [{"id": "W-001", "level": "L00", "start": [-200,-100], "end": [5200,-100],
                "thickness": 200, "height": 2700, "external": true, "provenance": {"...": "..."}}],
  "openings": [{"id": "D-001", "type": "door", "wall": "W-001", "offset": 2700,
                "width": 900, "height": 2100, "sill": 0, "provenance": {"...": "..."}}],
  "slabs":    []
}
```

Walls are centrelines with a thickness. An opening's `offset` is the distance along its wall's centreline from the wall's start to the opening's centre. `studio model check` applies the rules a schema cannot express: openings fit inside their walls, ids are unique, levels exist.

### The handoff, briefly

```json
{
  "contract": "archstudio.handoff/1.0",
  "task": "S1-05", "title": "Regulatory context register", "stage": "1",
  "role": {"id": "compliance-reviewer", "name": "Compliance Reviewer", "purpose": "..."},
  "what_to_do": "List the planning policy and building regulations that apply ...",
  "inputs": [{"from_task": "S0-02", "status": "done",
              "files": [{"id": "F-0002", "path": "00_brief/project-brief.md", "revision": "P01"}]}],
  "required_outputs": ["09_reports/regulatory-register.md"],
  "acceptance": ["Each entry names the regulation or policy, its source and the date checked", "..."],
  "rules": ["Work only inside the project folder. Never modify anything in 01_survey/originals.", "..."],
  "when_done": "Call task_complete ..."
}
```

A task is closed only when every required output exists in the project; the files are then registered in the index against the task.

### MCP tool contract

The studio server's tools take JSON-typed arguments and return a JSON object. Expected failures come back as `{"ok": false, "error": "..."}` rather than as protocol errors, so a client can read the reason and act on it. `project` is optional on every tool and defaults to the active project.

| Group | Tools |
| --- | --- |
| Orientation | `studio_status`, `project_create` |
| Intake | `intake_status`, `intake_answer`, `rfi_list`, `rfi_raise`, `rfi_answer` |
| Department | `department_board`, `department_next`, `department_run`, `task_claim`, `task_complete` |
| Index | `index_search`, `index_register`, `index_import`, `index_verify` |
| Model and outputs | `model_get`, `model_set`, `model_create_room`, `model_import_archlang`, `export_drawings`, `export_ifc` |
| Integrations | `integrations_list`, `integration_detail` |

There is deliberately no tool for sign-offs and no tool that reads credentials.
