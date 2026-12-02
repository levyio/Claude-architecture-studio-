# Claude-architecture-studio-

Open-source, local-first AI architecture studio integrating Claude Code, MCP and 17 architectural tools for photo-to-3D, floor plans, scan-to-BIM, CAD, parametric design, rendering, GIS and environmental analysis. Model-agnostic, modular and interoperable.

## Install

macOS or Linux, one command:

```sh
curl -fsSL https://raw.githubusercontent.com/levyio/Claude-architecture-studio-/main/install.sh | sh
```

or from a clone:

```sh
git clone https://github.com/levyio/Claude-architecture-studio-
cd Claude-architecture-studio-
./install.sh
```

The installer sets up an isolated environment inside the folder, registers you with your own installation, writes a private credentials file, checks everything and builds a reference room as a self-test. It asks before installing anything outside the folder. Details and Windows notes: [docs/INSTALL.md](docs/INSTALL.md).

## What you get

| | |
| --- | --- |
| **One orchestration layer** | A `studio` command and an MCP server with typed tools that any MCP client can use. |
| **A project index** | One register for every file across Blender, FreeCAD, IFC, CAD, GIS and renders: stable ids, revisions, hashes, which task made it and from what. |
| **An architecture department** | 14 roles and 34 tasks across RIBA stages 0-4. Automatic tasks, agent tasks and human sign-offs, with a live board showing what runs in parallel and what runs in sequence. |
| **Guided intake** | The studio asks for your brief and for the files to point at, in order. Anything missing becomes a tracked request for information instead of a guess. |
| **A working free path** | Canonical model → dimensioned plan (SVG, DXF) → IFC4 → Blender renders and walkthrough → schedules, quantities and reports. Tested end to end. |
| **An honest integration matrix** | All 17 tools from the brief plus 10 more, each marked working, untested or blocked, with licence, host program and pinned commit. |
| **Contracts** | JSON Schemas for the project record, building model, index, handoffs and RFIs, plus the protocols for units, naming, provenance and approvals. |

## Use it

```sh
studio demo        # build the reference room end to end
studio tools verify  # start every wired MCP server and list its tools
studio start       # your own project: asks for your brief and files, then runs the department
studio dept status # the board: stages, waves, who does what, progress
studio approve S2-G  # sign off a stage (asks for your operator PIN)
```

With Claude Code, open the folder and type `/studio-start`. Claude takes the brief with you, runs the automatic work and dispatches one subagent per role for the rest, in parallel where tasks allow. `/studio-run` continues, `/studio-status` shows the board.

The board after `studio demo`:

```
Reference room — department board
Progress ██████████████████████████░░░░ 88%  (14/16 tasks in scope)

Stage 1 · Preparation and briefing
  wave 3 · parallel ×5
    ✓ S1-01  Project execution plan        project-lead           auto     done
    – S1-02  Existing conditions survey    surveyor               auto     skipped
    ✓ S1-03  Site and context appraisal    site-analyst           auto     done
    ✓ S1-04  Climate baseline              environmental-analyst  auto     done
    ▶ S1-05  Regulatory context register   compliance-reviewer    agent    ready
Stage 2 · Concept design
  wave 5 · parallel ×5
    ✓ S2-02  Concept plans                 technical-designer     auto     done
    ✓ S2-03  Concept BIM model             bim-coordinator        auto     done
    ...
  wave 7 · sequential
    ○ S2-G   Stage 2 sign-off              project-lead           sign-off waiting
```

Outputs of that run are in [examples/reference-room](examples/reference-room). A three-room plan written as code and taken through Pascal, IFC and Blender is in [examples/garden-studio](examples/garden-studio); [docs/WORKFLOW.md](docs/WORKFLOW.md) walks through it.

## Blender and FreeCAD (the two host programs already wired in)

Install Blender and FreeCAD, then connect each to its MCP server.

```sh
uvx mcp-for-blender setup
```

The Blender setup wizard can install its addon and configure selected MCP clients. Review changes and keep Blender open with the addon server active. See https://github.com/ahujasid/mcp-for-blender for manual setup.

For FreeCAD:

```sh
git clone https://github.com/neka-nat/freecad-mcp.git
```

Copy `addon/FreeCADMCP` into the FreeCAD user addon directory, restart FreeCAD, select the MCP Addon workbench and start the RPC server. See https://github.com/neka-nat/freecad-mcp for platform-specific instructions.

The included [.mcp.json](.mcp.json) uses the upstream documented server commands (it also registers the studio's own server and ArchLang; see [docs/MCP-SETUP.md](docs/MCP-SETUP.md)). If registering manually instead of using the included configuration, run:

```sh
claude mcp add --scope project --transport stdio blender -- uvx mcp-for-blender
claude mcp add --scope project --transport stdio freecad -- uvx freecad-mcp
```

Avoid duplicate registrations. Review and approve the project servers, then verify:

```sh
claude mcp list
claude
```

Verify real tool calls and resulting geometry before treating either as working; both are still marked untested in the matrix.

## Intended pipeline

Photo/video/scan → calibrated reconstruction → canonical building model → editable floor plan → CAD/BIM and visualization → IFC/DXF and environmental analysis.

Built and tested so far: canonical building model → plan → IFC/DXF → visualization, on the synthetic reference room. Reconstruction from real imagery is the next stage.

## Constraints

- Free/open-source-first; proprietary CAD hosts are optional.
- Keep local services on loopback and retain approvals for arbitrary code execution.
- The studio's own dependencies are pinned in `uv.lock`. The `uvx` commands in `.mcp.json` follow upstream and are unpinned; the registry records the versions that were checked. Audit and pin before production.
- Inferred geometry is not a measured survey; qualified review is required for construction and compliance.
- Of the 17 candidate tools, four were run here with correct results (ArchLang, Pascal, ifc-lite, mesh2cad). Three more start their MCP server but need a desktop program for real work (Blender, FreeCAD, SketchUp). The rest have been verified upstream only.

## What is and is not working

Read [docs/STATUS.md](docs/STATUS.md) before relying on anything. In short:

- **Working and tested:** the studio core; the pipeline from a plan written as code to drawings, DXF, IFC, a Pascal scene, renders, walkthrough, schedules and reports; the MCP server; ArchLang, Pascal, ifc-lite, mesh2cad and build123d through their own MCP servers.
- **Untested here:** every integration that needs a desktop application. The Blender, FreeCAD, SketchUp and Rhino servers start and list their tools, but no modelling call was verified without the programs. 3D New Era AI, OpenConstructionDesign and others were not started.
- **Blocked on the free path:** SpatialLM (needs an NVIDIA GPU) and Revit (Windows and a licence).
- **Not built yet:** reconstruction from real photos. The survey task hands that to an agent with the upstream tools; the studio has only been proven on the synthetic reference room.

Nothing here checks building regulations or structure. Every drawing and report says so, and a qualified professional has to review the work before anyone builds from it.

## Documentation

- [docs/INSTALL.md](docs/INSTALL.md) — installation, host programs, credentials, uninstall
- [docs/ARCHITECTURE.md](docs/ARCHITECTURE.md) — how the pieces fit, with a diagram
- [docs/DEPARTMENT.md](docs/DEPARTMENT.md) — roles, stages, every task
- [docs/MCP-SETUP.md](docs/MCP-SETUP.md) — exact MCP install commands, the minimal config and the full wiring
- [docs/WORKFLOW.md](docs/WORKFLOW.md) — the sample workflow, step by step, with what ran
- [docs/INTEGRATIONS.md](docs/INTEGRATIONS.md) — the integration matrix
- [docs/CONTRACTS.md](docs/CONTRACTS.md) — protocols and data contracts
- [docs/SECURITY.md](docs/SECURITY.md) — credentials, approvals, what leaves your machine
- [docs/STATUS.md](docs/STATUS.md) — working, blocked, untested, and what comes next
- [docs/DEPENDENCIES.md](docs/DEPENDENCIES.md) — dependency inventory and licences

## Licence

This repository does not have a licence file yet. Until its owner adds one, the code is published but others have no stated right to reuse it. See the note in [docs/STATUS.md](docs/STATUS.md).
