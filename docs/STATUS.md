# Status: what works, what is blocked, what is untested

Last checked 2026-12-02 on Linux x86-64, Python 3.13, 2 CPU cores, no GPU, no desktop session. Run `uv run pytest` and `studio demo` to reproduce.

## Working (run and tested here)

| Area | Evidence |
| --- | --- |
| Installer | `./install.sh --yes` on a fresh clone with an empty home folder: environment, launcher, setup, doctor and demo complete. `studio start` was then run interactively in a terminal emulator: it asked for the brief, copied and indexed the photos it was pointed to, and stopped with two agent tasks ready. |
| Sign-up and credentials | Tests: file is 0600 in a 0700 folder outside the repo; existing values are never overwritten; set, rotate, encrypted export and import; wrong passphrase refused. |
| Project index | Tests: import copies and leaves sources untouched; an imported folder keeps its internal structure; stable ids that survive a rename or move; revision bump on change; a modified original stays flagged until its content is restored; owning program recognised by file type. |
| Audit log | Tests: hash chain and signatures verify; an edited line is detected. |
| Intake and RFIs | Tests: missing required answers open RFIs and hold the brief; answering closes them; pointed-to files are copied and indexed; a site measurement sets scale calibration. |
| Department engine | Tests: dependency waves, parallel groups, automatic runs, handoffs, completion only when outputs exist, sign-off refused to agents and to a wrong PIN, return-with-comments reopens the stage, blocked tasks retried on the next run. Six processes updating twelve tasks at once lose no update (a per-project file lock; without it the same test loses updates). |
| Reference room, 5000 × 4000 × 2700 mm | Tests: area exactly 20.00 m², external 5400 × 4400 mm, no overlapping wall solids. |
| Plans | SVG sheet at 1:50 on A3 with title block; DXF R2018 on AIA layers with four real dimensions (4000, 4400, 5000, 5400), audited clean, stable ids in extended data. |
| Elevations | Four orthographic elevations from the model. |
| IFC | IFC4 with walls, voided openings, door, window, slab, space, quantities and provenance property sets; IfcOpenShell schema validation passes; areas and counts match the model. |
| Renders and walkthrough | Blender 5.3 as the `bpy` module on CPU: exterior and interior stills, orbit frames, MP4 via ffmpeg, `.blend` and glTF. |
| Schedules, quantities, reports | Room, door, window and wall schedules; quantities; brief; execution plan; site appraisal; climate baseline (EPW parser tested on a synthetic file); solar study; concept report; review; issue package with hashes. |
| MCP server | Test starts the real server over stdio, lists 23 typed tools, calls three, and confirms a sign-off attempt is refused. `claude mcp list` shows `studio`, `blender` and `freecad` registered and awaiting your approval. |
| ArchLang (candidate 3) | CLI 1.69.0 compiled the studio's model to SVG and reported 20 m², matching. |
| ifc-lite (candidate 13) | CLI 0.49.4 read the studio's IFC: no geometry failures, both openings cut, 20 m² in its space schedule. |
| Contracts | `studio contracts`: project files and all 27 registry entries conform to their schemas. |

## Untested (confirmed upstream, not run here)

These need a desktop application, so they could not be run in a headless workspace. For each, the repository and commit exist, the licence file was read and the launch command is the one upstream documents. See [INTEGRATIONS.md](INTEGRATIONS.md).

OpenHouse 3D (1), Roomsmith (2), Pascal Editor (5), 3D New Era AI (6), MCP for Blender (7), Blender Skills (8), SketchUp MCP 2 (9), AutoCAD MCP (10), FreeCAD MCP (11), OpenConstructionDesign (14), mesh2cad (15), BlenderGIS (16), Ladybug (17), and the additions: RhinoMCP, Bonsai MCP, QGIS MCP, EnergyPlus MCP, OpenSCAD MCP, build123d MCP.

Also untested:

- **A live Claude Code session.** The 14 subagents and 3 slash commands are generated from the department definition and checked for consistency, but no agent task has been run by an actual agent yet.
- **macOS and Windows.** Everything was run on Linux. The installer is written for macOS and Linux; Windows has manual steps only.
- **A desktop Blender.** Renders were made with the `bpy` module. The code path for an installed Blender (`blender -b --python …`) uses the same script but was not run.
- **The MCP modes of ArchLang and ifc-lite.** Their CLIs were run; their MCP servers were not.

## Blocked on the free local path

| Tool | Why |
| --- | --- |
| SpatialLM (4) | Needs an NVIDIA GPU with CUDA 12.4 and model weights from Hugging Face. It also takes a point cloud, not photos. |
| rvt-mcp / Revit (12) | Windows only and needs a Revit licence. The free route to Revit users is the IFC export. |

SketchUp, Rhino and AutoCAD connectors are free, but the programs are not. They are optional profiles.

## Not built yet

- **Reconstruction from real photos or scans.** The brief asks for it after the synthetic room. The survey task detects source files, raises the scale-calibration RFI and hands the work to the surveyor agent with the upstream tools; no reconstruction has been run and no real imagery was available to test with.
- **Roofs, stairs, curved or sloping walls, multi-storey drawings.** The model schema allows several levels, but drawings assume one and nothing above wall-top height is modelled. The reference render is open-topped for that reason.
- **Sections and construction details.** Plans and elevations are generated; sections are agent work.
- **PDF sheets.** Sheets are SVG at true scale. Convert with any SVG tool.
- **IDS and BCF.** Listed in the exchange protocol, not produced by the studio yet. ifc-lite and Bonsai can.
- **An interior walkthrough path.** The film is an orbit around the building.
- **ArchLang export beyond simple plans.** The adapter covers axis-aligned rectangular rooms with centred openings.
- **A Windows installer.**
- **Continuous integration.** No GitHub Actions workflow is included, so no CI minutes are used. Tests run locally in about five seconds.

## Decisions for the repository owner

1. **Licence.** There is no licence file, so nobody else has a stated right to use, change or share this code. For a community project this is the first thing to settle. Dependencies to weigh: the studio drives Blender (`bpy`, GPL-3.0) in a separate process, imports IfcOpenShell (LGPL-3.0-or-later), and optionally Ladybug (AGPL-3.0). This is a choice for you, ideally with advice from someone qualified; it has not been made for you.
2. **Which optional profiles to support first** once a machine with the host programs is available: Blender MCP and FreeCAD MCP are already in `.mcp.json` and are the natural next ones to verify.
3. **Whether to add CI.** Public repositories get free minutes; a single manual-trigger workflow running `uv run pytest` would be enough.

## Next steps, in order

1. Run `/studio-run` in Claude Code on the reference room and fix whatever the first real agent task exposes.
2. On a machine with Blender and FreeCAD: verify both MCP servers with real tool calls and move them to *working*.
3. Real-room test: photos plus one tape measurement, through Roomsmith or OpenHouse 3D, into the canonical model as inferred geometry, then calibrate.
4. Roofs and multi-storey drawings.
5. IDS requirements and BCF issues from the review task.
