# Architecture

## The idea

Seventeen tools do not make a studio. What turns them into one is a shared record of the project that every tool reads and writes through: the same units, the same element ids, the same file register, the same rules about what counts as measured. This repository is that layer. The tools plug into it; none of them is required by it.

```mermaid
flowchart TB
    U([You]) -->|brief, files, sign-offs| CLI
    U --> CC

    subgraph Clients
        CLI[studio command line]
        CC[Claude Code<br/>14 role subagents · 3 commands]
        OTHER[Any other MCP client]
    end

    CC -->|MCP stdio| MCP
    OTHER -->|MCP stdio| MCP
    CLI --> CORE

    subgraph Studio["Studio core (this repository, Python)"]
        MCP[MCP server<br/>typed tools] --> CORE
        CORE[Orchestration]
        CORE --> INTAKE[Intake + RFI register]
        CORE --> DEPT[Department<br/>stages · waves · handoffs · gates]
        CORE --> INDEX[Project index + audit log]
        CORE --> GEO[Canonical building model]
        GEO --> PLAN[Plans: SVG, DXF]
        GEO --> IFC[IFC4 + validation]
        GEO --> RENDER[Blender scene, renders, walkthrough]
        GEO --> SCHED[Schedules, quantities, reports]
    end

    subgraph Project["Project folder (yours, plain files)"]
        REC[studio.project.json]
        FILES[00_brief … 10_issue]
        STATE[_studio/ index · workflow · rfi · audit]
    end
    CORE <--> Project

    subgraph Free["Free path — no account, no GPU"]
        BL[Blender / bpy]
        FC[FreeCAD MCP]
        AL[ArchLang]
        IL[ifc-lite]
        PE[Pascal · 3D New Era AI · Bonsai]
    end
    subgraph Optional["Optional profiles"]
        GPU[SpatialLM — NVIDIA GPU]
        PROP[SketchUp · Rhino · AutoCAD · Revit — paid hosts]
        CLOUD[Roomsmith renders · terrain services — network]
    end
    CC -.->|their own MCP servers| Free
    CC -.-> Optional
    RENDER --> BL
    PLAN -. cross-check .-> AL
    IFC -. cross-check .-> IL

    CRED[(credentials.env<br/>outside repo, 0600)] -.->|PIN for sign-off,<br/>audit key| CORE
```

## Layers

**Project folder.** A project is a plain folder you can back up, move or put in git. `studio.project.json` is the record: units, axes, origin, true north, scale calibration, stage and the brief. Numbered folders hold the work by discipline. `_studio/` holds the index, the workflow state, the RFI register, handoffs and the audit log.

**Canonical building model** (`03_model/building.model.json`). Levels, spaces, walls, openings and slabs in millimetres, each with a stable id and a provenance record. Plans, IFC, the Blender scene, schedules and quantities are all generated from it, so they cannot disagree with each other. Stable ids travel into every export: IFC `Tag` and the `ArchStudio_Provenance` property set, DXF extended data, the Blender object property `studio_id`.

**Project index** (`_studio/index.json`). One register for every file, whichever program made it. See [CONTRACTS.md](CONTRACTS.md).

**Department** (`data/department.json`). Tasks, roles, dependencies and outputs as data. The engine works out which tasks are ready, runs the automatic ones, writes handoffs for agents and holds stage sign-offs for a person. See [DEPARTMENT.md](DEPARTMENT.md).

**MCP server.** The same operations as the command line, as typed tools over stdio. It is provider-neutral: nothing in it is specific to Claude.

**Integration registry** (`data/integrations.json`). Every external tool with its licence, host program, pinned commit, install and launch commands, and how far it was verified. The docs matrix, `studio tools` and MCP config generation all read from it.

## Design decisions

- **The studio never needs an AI to do its own job.** Automatic tasks are deterministic code. Agents add judgement where it is needed: authoring a design, reconstructing a survey, writing a specification.
- **Agents work from written handoffs, not from conversation.** A handoff lists inputs by index id, required outputs and acceptance criteria. Work is accepted only when the output files exist.
- **Missing information is a first-class object.** An RFI names the question and the tasks it blocks. Nothing is guessed silently.
- **Provenance is on the geometry.** Every element says whether it was measured, inferred, approved, designed or synthetic. Drawings made from inferred geometry carry a warning in the title block.
- **Sign-offs are human.** The MCP server has no approve tool. `studio approve` needs the operator PIN from the credentials file.
- **Local by default.** The server speaks stdio only. The optional cross-checks that fetch packages over the network are off until you switch them on.
- **Upstream tools stay upstream.** Nothing is vendored. The registry pins what was checked; you install the tools you want.

## Source layout

```
install.sh                    one-step installer
.mcp.json                     MCP servers for Claude Code (no secrets)
.claude/agents/               one subagent per department role (generated)
.claude/commands/             /studio-start, /studio-run, /studio-status
src/archstudio/
  cli.py                      the studio command
  mcp_server.py               MCP tools
  onboarding.py  secrets.py   setup and the credentials file
  project.py  index.py  audit.py
  intake.py                   questions and the RFI register
  department.py  deliverables.py  agents.py
  geometry/                   model, drawings, ifc, blender_scene
  climate.py  render.py  external.py  registry.py  contracts.py
  data/                       department, intake, integrations, schemas
tests/                        smoke tests
examples/reference-room/      outputs of `studio demo`
docs/
```
