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
| Department engine | Tests: dependency waves, parallel groups, automatic runs, handoffs, completion only when outputs exist, sign-off refused to agents and to a wrong PIN, a returned stage is held until its tasks are reworked and it is resubmitted, an open question holds the tasks it blocks, blocked tasks retried on the next run. Six processes updating twelve tasks at once lose no update (a per-project file lock; without it the same test loses updates). |
| Reference room, 5000 × 4000 × 2700 mm | Tests: area exactly 20.00 m², external 5400 × 4400 mm, no overlapping wall solids. |
| Plans | SVG sheet at 1:50 on A3 with title block; DXF R2018 on AIA layers with four real dimensions (4000, 4400, 5000, 5400), audited clean, stable ids in extended data. |
| Elevations | Four orthographic elevations from the model. |
| IFC | IFC4 with walls, voided openings, door, window, slab, space, quantities and provenance property sets; IfcOpenShell schema validation passes; areas and counts match the model. |
| Renders and walkthrough | Blender 5.3 as the `bpy` module on CPU: exterior and interior stills, orbit frames, MP4 via ffmpeg, `.blend` and glTF. |
| Schedules, quantities, reports | Room, door, window and wall schedules; quantities; brief; execution plan; site appraisal; climate baseline (EPW parser tested on a synthetic file); solar study; concept report; review; issue package with hashes. |
| MCP server | Test starts the real server over stdio, lists 24 typed tools, calls three, and confirms a sign-off attempt is refused. `claude mcp list` shows the servers in `.mcp.json` registered and awaiting your approval. |
| ArchLang (candidate 3) | CLI 1.69.0 and MCP server 0.2.54 both ran. Plans as code are imported into the building model (`studio model import-arch`), and the model is exported back to ArchLang as a cross-check; areas agree in both directions on a three-room plan. |
| ifc-lite (candidate 13) | CLI 0.49.4 read the studio's IFC: no geometry failures, every opening cut, areas in its space schedule. Its MCP server ran too: 161 tools, model audit 100/100. |
| Pascal Editor (candidate 5) | Its MCP server ran headless with no account: `studio export pascal` built a three-room plan's 8 walls and 5 openings in a Pascal scene and read them back at the right lengths. The browser editor was not opened. |
| mesh2cad (candidate 15) | Its MCP server converted a box mesh into a valid STEP solid with the exact volume. Only that simple part was tried. |
| build123d MCP (added) | Its MCP server built and measured a solid. |
| MCP wiring | `studio tools verify` starts each server for real and lists its tools. Nine third-party servers started here; see the *MCP server here* column in the matrix. |
| Contracts | `studio contracts`: project files and all 27 registry entries conform to their schemas. |

## Untested (confirmed upstream, not run here)

These need a desktop application or real imagery, so they could not be run in a headless workspace. For each, the repository and commit exist, the licence file was read and the launch command is the one upstream documents. See [INTEGRATIONS.md](INTEGRATIONS.md).

- **MCP server starts, host missing:** MCP for Blender (7), FreeCAD MCP (11), SketchUp MCP 2 (9) and RhinoMCP each start here and list their tools, but every real action needs the program itself. A server that starts is not an integration that works, so these stay untested.
- **Not started at all:** OpenHouse 3D (1), Roomsmith (2), 3D New Era AI (6), Blender Skills (8), AutoCAD MCP (10), OpenConstructionDesign (14), BlenderGIS (16), Ladybug (17), and the additions Bonsai MCP, QGIS MCP, EnergyPlus MCP and OpenSCAD MCP.

Also untested:

- **A live Claude Code session.** The 14 subagents and 3 slash commands are generated from the department definition and checked for consistency, but no agent task has been run by an actual agent yet.
- **macOS and Windows.** Everything was run on Linux. The installer is written for macOS and Linux; Windows has manual steps only.
- **A desktop Blender.** Renders were made with the `bpy` module. The code path for an installed Blender (`blender -b --python …`) uses the same script but was not run.
- **Skills.** The skill packs of ArchLang, Pascal and Blender Skills were not installed; their commands are listed in MCP-SETUP.md.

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
- **ArchLang beyond simple plans.** Import and export cover axis-aligned rectangular rooms with `walls from rooms`; the export maps centred openings only. Other plans are refused with a reason.
- **Pascal round trip.** The model goes into Pascal; changes made in Pascal do not come back yet.
- **Tidy dimensions on multi-room plans.** Per-room dimension chains can run through labels in small rooms. Rooms that are not rectangles parallel to the axes get an area but no clear dimensions.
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
