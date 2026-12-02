# Installation

## Requirements

| | Needed | Notes |
| --- | --- | --- |
| Operating system | macOS or Linux | Tested on Linux x86-64. macOS arm64 is expected to work and is untested. Windows: see below. |
| git | yes | To get the repository. |
| uv | yes | The installer offers to install it with the official script. |
| Python | no | uv downloads Python 3.13 into the project if you do not have it. |
| Blender | optional | For renders. Without it the installer offers the headless `bpy` module instead. |
| Node.js | optional | For the ArchLang and ifc-lite cross-checks and for several MCP servers. |
| ffmpeg | optional | To turn walkthrough frames into a video. |
| Claude Code | optional | For the agent tasks. The automatic tasks run without any AI. |

Nothing needs a GPU, an account or an API key.

## Install

```sh
./install.sh
```

The five steps it takes:

1. **Gets the repository**, only if you ran it through `curl | sh`. It clones into `~/architecture-studio` (change with `--dir`).
2. **Checks for uv** and asks before installing it.
3. **Installs the studio** into `.venv` inside the folder. Versions are pinned in `uv.lock`. It asks whether to add the headless Blender module when no desktop Blender is found, and whether to put a `studio` launcher in `~/.local/bin`.
4. **Runs `studio setup`** (next section).
5. **Runs `studio doctor`** and offers to build the reference room as a self-test.

Options: `--yes` (no questions), `--no-render`, `--no-demo`, `--dir PATH`.

## Setup: your sign-up and credentials file

`studio setup` registers you with your own installation. It runs inside the installer and you can run it again at any time; it never overwrites credentials that already exist.

1. **Your details**: name, practice, country, units. Stored in `~/.config/archstudio/profile.json`.
2. **Credentials**: generated from the operating system's secure random source and written to one file:

   ```
   ~/.config/archstudio/credentials.env        (Linux, macOS)
   %APPDATA%\archstudio\credentials.env        (Windows)
   ```

   The file is readable only by your user account (mode 0600, in a 0700 folder). It lives outside the repository and outside every project, so it cannot be committed or issued with a design package by accident.

   | Name | What it is for |
   | --- | --- |
   | `STUDIO_INSTALL_ID` | Random id of this installation, stamped into provenance records. |
   | `STUDIO_AUDIT_KEY` | Signs the audit log so later edits are detectable. |
   | `STUDIO_OPERATOR_PIN` | The PIN you type to sign off a stage. Agents are never given it. |
   | `STUDIO_BACKUP_PASSPHRASE` | Default passphrase for encrypted backups of the file. |

3. **Programs on this computer**: Blender, FreeCAD, QGIS, SketchUp, Rhino, Docker, Node.js, a GPU. Detected, never installed for you.
4. **Third-party keys**: optional slots for the few integrations that use an outside service. Setup shows where to get each key and stores what you paste.

   The studio cannot create accounts with other companies for you. Signing up to a third-party service is something only you can do; the studio keeps the resulting key in the same private file.

### Changing credentials later

```sh
studio secrets list                       # what is set, values masked
studio secrets show STUDIO_OPERATOR_PIN   # print one value
studio secrets set STUDIO_OPERATOR_PIN    # type a new value (hidden)
studio secrets rotate STUDIO_AUDIT_KEY    # replace with a new random value
studio secrets export ~/studio-backup.enc # encrypted backup (scrypt + Fernet)
studio secrets import ~/studio-backup.enc
studio secrets path                       # where the file is
```

You can also edit the file by hand: `NAME=value`, one per line.

## Check

```sh
studio doctor     # the installation
studio demo       # builds the reference room: plan, DXF, IFC, renders, reports
uv run pytest     # the test suite
```

## Connect an MCP client

`.mcp.json` in the repository already registers four servers for Claude Code (exact commands for every tool: [MCP-SETUP.md](MCP-SETUP.md)):

| Server | Command | Needs |
| --- | --- | --- |
| `studio` | `uv run --quiet studio mcp` | nothing else |
| `archlang` | `npx -y @chanmeng666/archlang-mcp@0.2.54` | Node.js |
| `blender` | `uvx mcp-for-blender` | Blender open with the add-on (`uvx mcp-for-blender install-addon`) |
| `freecad` | `uvx freecad-mcp` | FreeCAD open with the add-on and its RPC server started |

Open the folder in Claude Code and approve the servers when asked. `claude mcp list` shows them.

Add more integrations when you have their host program:

```sh
studio tools list                              # everything known, with state
studio tools show archlang                     # one integration in full
studio tools verify                            # start each wired server and list its tools
studio tools mcp-config --profile free --write # everything on the free path; existing entries are kept
studio tools mcp-config pascal-editor --write  # or one at a time
studio tools enable archlang ifc-lite          # switch on the npx cross-checks
```

Only integrations with an upstream-documented launch command can be added this way. For another MCP client, use the same `command` and `args` in that client's configuration.

## Host programs

| Program | Cost | Used for | Where |
| --- | --- | --- | --- |
| Blender 5.x | free | modelling, renders, BlenderGIS, Bonsai | <https://www.blender.org/download/> |
| FreeCAD | free | parametric parts | <https://www.freecad.org/downloads.php> |
| QGIS | free | site and GIS | <https://qgis.org/download/> |
| OpenSCAD | free | parametric solids | <https://openscad.org/downloads.html> |
| SketchUp | paid | optional profile | Trimble |
| Rhino 8 | paid | optional profile | McNeel |
| AutoCAD / AutoCAD LT | paid, Windows | optional profile | Autodesk |
| Revit | paid, Windows | optional profile | Autodesk |

A free connector does not make its host program free. The free path (Blender, FreeCAD, IFC, DXF) covers the full pipeline; the paid hosts are optional.

## Windows

The installer script is for macOS and Linux. On Windows the manual route should work but has not been tested:

```powershell
winget install --id=astral-sh.uv -e
git clone https://github.com/levyio/Claude-architecture-studio-
cd Claude-architecture-studio-
uv sync
uv run studio setup
uv run studio demo
```

## Update and uninstall

```sh
git pull && uv sync            # update
rm -rf .venv                   # remove the environment
rm ~/.local/bin/studio         # remove the launcher
rm -rf ~/.config/archstudio    # remove your profile and credentials (back them up first)
```

Projects are ordinary folders (by default under `projects/`). Deleting the studio does not delete them.
