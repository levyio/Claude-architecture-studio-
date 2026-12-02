# Sample workflow: from a room to a building model, drawings and renders

The brief's chain is:

```
phone photo / video ─► reconstruction ─► ArchLang plan ─► Pascal or 3D New Era AI model ─► Blender render and walkthrough ─► IFC / Revit / AutoCAD
     (Roomsmith, SpatialLM)                   │                    │                            │                              │
                                              └──────── canonical building model (this repository) ─────────┘
```

Every arrow passes through the studio's canonical building model, so each tool can be swapped without the others noticing. This page walks the chain with the exact commands, and says for each step whether it was run here.

| Step | Tool | Run here? |
| --- | --- | --- |
| 1. Photos or scan → measured room | Roomsmith, SpatialLM, OpenHouse 3D | **No.** Needs real imagery; SpatialLM also needs an NVIDIA GPU. |
| 2. Plan as code | ArchLang | **Yes.** CLI and MCP server. |
| 3. Plan → canonical model | studio | **Yes.** |
| 4. Model → editable 3D building | Pascal | **Yes**, headless through Pascal's MCP server. The browser editor was not opened. |
| 4b. Same, alternative | 3D New Era AI | **No.** Desktop app. |
| 5. Dimensioned plan, DXF | studio (ezdxf) | **Yes.** |
| 6. BIM model | studio (IfcOpenShell), checked by ifc-lite | **Yes.** |
| 7. Renders and walkthrough | Blender | **Yes**, with headless Blender (`bpy`). Blender MCP with a desktop Blender: **no**. |
| 8. Revit / AutoCAD | rvt-mcp, AutoCAD MCP | **No.** Paid Windows programs. They read the IFC and DXF from steps 5 and 6. |

So the middle and the end of the chain are proven; the front (real imagery in) is not yet.

## The part that runs today

The outputs of this exact sequence are in [`examples/garden-studio`](../examples/garden-studio).

### 2 · Write the plan as code

`plan.arch` — a studio, a store and an entry porch:

```arch
plan "Garden studio" {
  units mm
  grid 50
  north up
  dims auto all
  room id=studio at (0,0) size 5000x4000 label "Studio" uses office
  room id=store right-of studio size 2000x4000 label "Store" uses storage
  room id=porch below studio size 3000x1500 label "Entry" uses entry
  walls from rooms exterior 200 partition 100
  door on porch.bottom at center width 900 swing into porch
  door between porch and studio at center width 900 swing into studio
  door between studio and store at center width 800 swing into store
  window on studio.top at center width 1800
  window on store.right at center width 900
}
```

Check it with ArchLang itself (in Claude Code the `archlang` MCP server does the same through its `validate`, `lint` and `describe` tools):

```sh
npx -y @chanmeng666/archlang validate plan.arch
```

### 3 · Make it the building model

```sh
studio project new "Garden studio"
studio model import-arch plan.arch
```

```
✓ Imported plan.arch: 3 room(s), 8 wall(s), 5 opening(s). Geometry marked 'designed'.
✓ Model valid: 32.5 m² net, 7400 × 5900 mm external.
```

The importer places exterior walls outside the room faces and centres partitions on shared edges, with no overlapping wall solids at corners. It covers rectangular rooms with `walls from rooms`; anything else is refused with a reason. The geometry is marked `designed`: a proposal whose dimensions are the intent.

An agent does the same with one tool call: `model_import_archlang`.

### 4 · Push it into Pascal

```sh
studio export pascal
```

```
✓ Pascal: 8/8 walls and 5/5 openings read back; lengths match.
```

This starts Pascal's own MCP server locally (no account, no editor window), creates each wall, door and window with Pascal's tools, reads the walls back and compares their lengths with the model. The scene is saved as `03_model/pascal-scene.json`, which the Pascal editor can load (`npx @pascal-app/cli editor`). Pascal refuses GLB export in headless mode; that needs its browser renderer. Pascal keeps its own working data in `~/.pascal`; the first run downloads its CLI from npm.

### 5 – 7 · Drawings, BIM, renders

```sh
studio intake            # the brief; a few required answers
studio dept run          # everything automatic, in dependency order
```

```
Wave 5 · in parallel ×5: S2-02, S2-03, S2-04, S2-05, S2-06
  ✓ S2-02  Plan sheet at 1:50 on A3; DXF audited clean with 8 dimension(s), extent 7400 × 5900 mm. ArchLang cross-check agrees on area.
  ✓ S2-03  IFC4 written and validated: 8 walls, 3 door(s), 2 window(s), 3 space(s); areas match the model. ifc-lite cut every opening.
  ✓ S2-05  Exterior and interior rendered in Blender 5.3.0 (bpy); scene saved as .blend and glTF.
  ✓ S2-08  9/9 checks pass.
```

Or one at a time: `studio export plans`, `studio export ifc`, `studio export render --walkthrough 36`.

Two independent tools check the result: ArchLang recompiles the model and agrees on the area, and ifc-lite opens the IFC and cuts every opening.

### 8 · Into Revit or AutoCAD

Open `05_bim/model.ifc` in Revit (or any IFC program) and `04_drawings/A-100_ground-floor-plan.dxf` in AutoCAD (or any CAD program). The connectors that would drive those programs directly need Windows and a licence and were not run; see the [integration matrix](INTEGRATIONS.md).

## The part that does not run yet: photos in

What is in place:

- `studio start` asks you to point at photos, scans and existing drawings, copies them into `01_survey/originals/` untouched, and asks for one real measurement to calibrate scale.
- The survey task (S1-02) then hands the surveyor agent a written brief naming the tools: Roomsmith or OpenHouse 3D for photos, SpatialLM for point clouds.
- Whatever comes back enters the model as `inferred`, with a confidence value, and every drawing made from it carries a warning until a measurement confirms it.

What is not in place: nobody has run that reconstruction. It needs real, consented imagery, and for SpatialLM an NVIDIA GPU. A single photograph cannot give accurate dimensions; the calibration measurement is what turns an estimate into a survey.

## With Claude Code

```
/studio-start        take the brief, point to files
/studio-run          automatic tasks, then one subagent per role for the rest
/studio-status       the board
```

The concept designer agent writes the ArchLang plan, checks it with the ArchLang server and imports it; the BIM coordinator pushes it to Pascal or Blender; the visualiser renders. Agent tasks have not yet been run in a live session: see [STATUS.md](STATUS.md).
