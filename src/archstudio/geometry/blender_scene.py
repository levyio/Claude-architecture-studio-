"""Build the canonical model in Blender, then render stills and a walkthrough.

Runs two ways, with the same result:

    blender -b --python blender_scene.py -- model.json outdir [options]
    python blender_scene.py model.json outdir [options]     (the `bpy` wheel)

It is a plain script on purpose: Blender's bundled Python does not have the
studio installed, so this file imports nothing from the package.

Outputs in outdir: scene.blend, model.glb, render_exterior.png,
render_interior.png, and (with --walkthrough N) frames/ plus walkthrough.mp4
when ffmpeg is available.
"""
import json
import math
import os
import shutil
import subprocess
import sys

import bpy  # type: ignore
from mathutils import Vector  # type: ignore

MM = 0.001  # Blender scene is in metres.


def _args():
    argv = sys.argv[sys.argv.index("--") + 1:] if "--" in sys.argv else sys.argv[1:]
    opts = {"samples": 24, "width": 960, "height": 540, "walkthrough": 0, "device": "CPU"}
    positional = []
    it = iter(argv)
    for a in it:
        if a.startswith("--") and a[2:] in opts:
            value = next(it)
            opts[a[2:]] = value if a[2:] == "device" else int(value)
        else:
            positional.append(a)
    if len(positional) != 2:
        raise SystemExit("usage: blender_scene.py MODEL.json OUTDIR [--samples N] "
                         "[--width W] [--height H] [--walkthrough FRAMES] [--device CPU|GPU]")
    return positional[0], positional[1], opts


def _material(name, rgba, roughness=0.8):
    mat = bpy.data.materials.new(name)
    mat.use_nodes = True
    bsdf = mat.node_tree.nodes.get("Principled BSDF")
    if bsdf:
        bsdf.inputs["Base Color"].default_value = rgba
        bsdf.inputs["Roughness"].default_value = roughness
    return mat


def _box(name, origin, ux, uy, length, thickness, z0, height, mat, stable_id, collection):
    """A box in a wall's local frame: x along the wall, y across, z up (all mm)."""
    if length <= 0 or height <= 0:
        return None
    nx, ny = -uy, ux
    h = thickness / 2
    corners = []
    for z in (z0, z0 + height):
        for along, across in ((0, -h), (length, -h), (length, h), (0, h)):
            x = origin[0] + ux * along + nx * across
            y = origin[1] + uy * along + ny * across
            corners.append((x * MM, y * MM, z * MM))
    faces = [(0, 1, 2, 3), (7, 6, 5, 4), (0, 4, 5, 1), (1, 5, 6, 2), (2, 6, 7, 3), (3, 7, 4, 0)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(corners, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    obj["studio_id"] = stable_id
    obj.data.materials.append(mat)
    collection.objects.link(obj)
    return obj


def _prism(name, polygon, z0, height, mat, stable_id, collection):
    n = len(polygon)
    verts = [(x * MM, y * MM, z0 * MM) for x, y in polygon]
    verts += [(x * MM, y * MM, (z0 + height) * MM) for x, y in polygon]
    faces = [tuple(reversed(range(n))), tuple(range(n, 2 * n))]
    faces += [(i, (i + 1) % n, n + (i + 1) % n, n + i) for i in range(n)]
    mesh = bpy.data.meshes.new(name)
    mesh.from_pydata(verts, [], faces)
    mesh.update()
    obj = bpy.data.objects.new(name, mesh)
    obj["studio_id"] = stable_id
    obj.data.materials.append(mat)
    collection.objects.link(obj)
    return obj


def build(model):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    scene = bpy.context.scene
    scene.unit_settings.system = "METRIC"
    scene.unit_settings.scale_length = 1.0
    coll = bpy.data.collections.new(model.get("name", "Building"))
    scene.collection.children.link(coll)
    wall_mat = _material("Wall", (0.72, 0.70, 0.66, 1))
    slab_mat = _material("Floor", (0.55, 0.42, 0.30, 1), 0.6)
    glass = _material("Glass", (0.65, 0.80, 0.90, 1), 0.05)
    door_mat = _material("Door", (0.35, 0.24, 0.16, 1), 0.5)
    ground_mat = _material("Ground", (0.50, 0.55, 0.45, 1), 1.0)

    by_wall = {}
    for op in model.get("openings", []):
        by_wall.setdefault(op["wall"], []).append(op)
    for wall in model.get("walls", []):
        (x1, y1), (x2, y2) = wall["start"], wall["end"]
        length = math.hypot(x2 - x1, y2 - y1)
        ux, uy = (x2 - x1) / length, (y2 - y1) / length
        t, hgt = wall["thickness"], wall["height"]
        # Split the wall around its openings instead of using booleans: exact and robust.
        cursor = 0.0
        ops = sorted(by_wall.get(wall["id"], []), key=lambda o: o["offset"])
        for i, op in enumerate(ops):
            a = op["offset"] - op["width"] / 2
            b = op["offset"] + op["width"] / 2
            o_a = (x1 + ux * cursor, y1 + uy * cursor)
            _box(f"{wall['id']}.seg{i}", o_a, ux, uy, a - cursor, t, 0, hgt, wall_mat, wall["id"], coll)
            o_op = (x1 + ux * a, y1 + uy * a)
            sill = op.get("sill", 0.0)
            _box(f"{wall['id']}.below{i}", o_op, ux, uy, op["width"], t, 0, sill, wall_mat, wall["id"], coll)
            head = sill + op["height"]
            _box(f"{wall['id']}.above{i}", o_op, ux, uy, op["width"], t, head, hgt - head, wall_mat, wall["id"], coll)
            if op["type"] == "window":
                _box(op["id"], o_op, ux, uy, op["width"], 12, sill, op["height"], glass, op["id"], coll)
            else:
                # Door leaf shown open at 90 degrees so the interior is visible from outside.
                _box(op["id"], o_op, -uy, ux, op["width"], 40, sill, op["height"], door_mat, op["id"], coll)
            cursor = b
        o_end = (x1 + ux * cursor, y1 + uy * cursor)
        _box(f"{wall['id']}.seg{len(ops)}", o_end, ux, uy, length - cursor, t, 0, hgt, wall_mat, wall["id"], coll)
    for slab in model.get("slabs", []):
        _prism(slab["id"], slab["polygon"], -slab["thickness"], slab["thickness"], slab_mat, slab["id"], coll)

    xs, ys = [], []
    for wall in model.get("walls", []):
        xs += [wall["start"][0], wall["end"][0]]
        ys += [wall["start"][1], wall["end"][1]]
    cx, cy = (min(xs) + max(xs)) / 2, (min(ys) + max(ys)) / 2
    span = max(max(xs) - min(xs), max(ys) - min(ys))
    top = max(w["height"] for w in model["walls"])
    g = span * 4
    _prism("Ground", [(cx - g, cy - g), (cx + g, cy - g), (cx + g, cy + g), (cx - g, cy + g)],
           -260, 50, ground_mat, "ground", coll)
    return scene, (cx, cy, span, top)


def light_and_camera(scene, frame):
    cx, cy, span, top = frame
    sun_data = bpy.data.lights.new("Sun", "SUN")
    sun_data.energy = 2.2
    sun_data.angle = math.radians(3)
    sun = bpy.data.objects.new("Sun", sun_data)
    sun.rotation_euler = (math.radians(50), 0, math.radians(35))
    scene.collection.objects.link(sun)
    world = bpy.data.worlds.new("World")
    world.use_nodes = True
    bg = world.node_tree.nodes.get("Background")
    if bg:
        bg.inputs["Color"].default_value = (0.78, 0.86, 0.95, 1)
        bg.inputs["Strength"].default_value = 0.55
    scene.world = world
    cam_data = bpy.data.cameras.new("Camera")
    cam_data.lens = 24
    cam = bpy.data.objects.new("Camera", cam_data)
    scene.collection.objects.link(cam)
    scene.camera = cam
    return cam


def look_at(cam, position, target):
    cam.location = Vector(position)
    direction = Vector(target) - Vector(position)
    cam.rotation_euler = direction.to_track_quat("-Z", "Y").to_euler()


def configure_render(scene, opts):
    scene.render.engine = "CYCLES"
    scene.cycles.samples = opts["samples"]
    scene.cycles.use_denoising = False
    scene.cycles.device = "GPU" if opts["device"] == "GPU" else "CPU"
    scene.render.resolution_x = opts["width"]
    scene.render.resolution_y = opts["height"]
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "PNG"


def main():
    model_path, outdir, opts = _args()
    with open(model_path, "r", encoding="utf-8") as fh:
        model = json.load(fh)
    os.makedirs(outdir, exist_ok=True)
    scene, frame = build(model)
    cx, cy, span, top = frame
    cam = light_and_camera(scene, frame)
    configure_render(scene, opts)
    cxm, cym, sp, tp = cx * MM, cy * MM, span * MM, top * MM
    results = {"blender": bpy.app.version_string, "objects": len(bpy.data.objects)}

    # Exterior: three-quarter view from the south-east, above head height.
    look_at(cam, (cxm + sp * 1.25, cym - sp * 1.45, tp * 1.55), (cxm, cym, tp * 0.42))
    scene.render.filepath = os.path.join(outdir, "render_exterior.png")
    bpy.ops.render.render(write_still=True)
    results["exterior"] = scene.render.filepath

    # Interior: eye height (1.6 m), standing by the south wall, looking north.
    cam.data.lens = 16
    look_at(cam, (cxm - sp * 0.28, cym - sp * 0.26, 1.6), (cxm + sp * 0.2, cym + sp * 0.4, 1.35))
    scene.render.filepath = os.path.join(outdir, "render_interior.png")
    bpy.ops.render.render(write_still=True)
    results["interior"] = scene.render.filepath

    frames = opts["walkthrough"]
    if frames > 0:
        cam.data.lens = 22
        fdir = os.path.join(outdir, "frames")
        os.makedirs(fdir, exist_ok=True)
        for i in range(frames):
            ang = math.radians(-70 + 360 * i / frames)
            look_at(cam, (cxm + math.cos(ang) * sp * 1.7, cym + math.sin(ang) * sp * 1.7, tp * 1.25),
                    (cxm, cym, tp * 0.45))
            scene.render.filepath = os.path.join(fdir, f"frame_{i:04d}.png")
            bpy.ops.render.render(write_still=True)
        results["frames"] = frames
        ffmpeg = shutil.which("ffmpeg")
        if ffmpeg:
            video = os.path.join(outdir, "walkthrough.mp4")
            cmd = [ffmpeg, "-y", "-loglevel", "error", "-framerate", "12",
                   "-i", os.path.join(fdir, "frame_%04d.png"),
                   "-pix_fmt", "yuv420p", "-vf", "pad=ceil(iw/2)*2:ceil(ih/2)*2", video]
            if subprocess.run(cmd).returncode == 0:
                results["walkthrough"] = video

    blend = os.path.join(outdir, "scene.blend")
    bpy.ops.wm.save_as_mainfile(filepath=os.path.abspath(blend))
    results["blend"] = blend
    try:
        glb = os.path.join(outdir, "model.glb")
        bpy.ops.export_scene.gltf(filepath=glb, export_format="GLB")
        results["glb"] = glb
    except Exception as exc:  # The glTF add-on is optional in some builds.
        results["glb_error"] = str(exc)[:200]
    with open(os.path.join(outdir, "render_report.json"), "w", encoding="utf-8") as fh:
        json.dump(results, fh, indent=2)
    print("STUDIO_RENDER_RESULT " + json.dumps(results))


if __name__ == "__main__":
    main()
