"""Compare both Blender projects and re-import the two V14 GLBs, optionally rendering proofs."""
import hashlib
import json
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector


ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / "models"
BASE = MODELS / "CSAW_13.blend"
PANELS = {"Grip • wraparound stipple", "Grip • wraparound stipple.001"}


def poses(first):
    scene = bpy.context.scene
    modules = sorted(bpy.data.objects["CSAW"].children, key=lambda ob: ob.name)
    assert [ob["moduleIndex"] for ob in modules] == list(range(1, 23))
    assert scene.render.fps / scene.render.fps_base == 24
    samples = []
    for i in range(first, first + 552):
        scene.frame_set(i)
        samples.append([tuple(v for row in ob.matrix_world for v in row) for ob in modules])
    scene.frame_set(first)
    return np.array(samples)


def geometry(mesh):
    digest = hashlib.sha256()
    for items, prop, size, dtype in [
        (mesh.vertices, "co", 3, np.float32),
        (mesh.edges, "vertices", 2, np.int32),
        (mesh.loops, "vertex_index", 1, np.int32),
        (mesh.polygons, "loop_start", 1, np.int32),
        (mesh.polygons, "material_index", 1, np.int32),
    ]:
        raw = np.empty(len(items) * size, dtype=dtype)
        items.foreach_get(prop, raw)
        digest.update(raw)
    return digest.digest()


def snapshot(path):
    bpy.ops.wm.open_mainfile(filepath=str(path), use_scripts=False)
    scene = bpy.context.scene
    assert (scene.frame_start, scene.frame_end) == (1, 552)
    animation = poses(1)
    cuts = sorted((m.frame, m.name, m.camera.name) for m in scene.timeline_markers)
    assert len(cuts) == 13
    objects = {}
    materials = {}
    for ob in scene.objects:
        objects[ob.name] = (ob.type, ob.parent.name if ob.parent else None,
                            tuple(v for row in ob.matrix_local for v in row),
                            geometry(ob.data) if ob.type == "MESH" else None)
        materials[ob.name] = tuple(s.material.name if s.material else None for s in ob.material_slots)
    return animation, cuts, objects, materials


def check_images(expected=6):
    packed = set()
    for im in bpy.data.images:
        if im.type != "IMAGE":
            continue
        # Strip Blender's relative prefix before pathlib sees a Windows UNC path.
        assert im.packed_file and im.filepath.replace("\\", "/").startswith("//surface/")
        name = Path(im.filepath[2:]).name
        assert im.packed_files[0].filepath.replace("\\", "/") == "//surface/" + name
        assert im.packed_file.data == (MODELS / "surface" / name).read_bytes(), name
        packed.add(name)
    assert len(packed) == expected
    return sorted(packed)


def render(out, prefix, imported=False, shots=None, base=BASE):
    # Only change the in-memory scene, after checking the actual camera cuts.
    scene = bpy.context.scene
    if imported:
        with bpy.data.libraries.load(str(base)) as (_, dst):
            dst.objects = ["Key", "Rim", "Card", "Fill", "Kicker", "Strip"]
            dst.worlds = ["Studio • neutral"]
        for lamp in dst.objects:
            scene.collection.objects.link(lamp)
        scene.world = dst.worlds[0]
    for marker in scene.timeline_markers:
        marker.camera = None
    scene.render.engine = "CYCLES"
    if "--optix" in sys.argv:
        prefs = bpy.context.preferences.addons["cycles"].preferences
        prefs.compute_device_type = "OPTIX"
        prefs.refresh_devices()
        for device in prefs.devices:
            device.use = device.type == "OPTIX"
        scene.cycles.device = "GPU"
    scene.cycles.samples = 48
    scene.cycles.max_bounces = 4
    scene.cycles.use_denoising = True
    scene.cycles.use_adaptive_sampling = False
    scene.cycles.seed = 14
    scene.view_settings.view_transform = "AgX"
    scene.view_settings.look = "AgX - Medium High Contrast"
    scene.view_settings.exposure = 0
    scene.render.resolution_percentage = 100
    scene.render.image_settings.file_format = "WEBP"
    scene.render.image_settings.color_mode = "RGBA"
    scene.render.image_settings.quality = 98
    scene.render.film_transparent = True
    cam = bpy.data.objects.new("Review", bpy.data.cameras.new("Review"))
    scene.collection.objects.link(cam)
    cam.data.type = "ORTHO"
    scene.camera = cam
    if shots is None:
        shots = [
            ("grip", (1.31, 0, -1.01), (0.14, 1, 0.16), 1.56, 1248, 1376),
            ("grain", (1.32, 0, -1.11), (-0.32, 1, 0.22), 0.83, 1440, 960),
            ("reverse", (1.30, 0, -1.01), (-0.46, -1, 0.1), 1.56, 1248, 1376),
        ]
        if imported:
            shots = shots[:1]
        elif prefix == "14":
            shots.append(("overview", (0, 0, -0.415), (0.33, 1, 0.24), 8.82, 2304, 1024))
    for name, target, direction, scale, width, height in shots:
        cam.location = Vector(target) + Vector(direction).normalized() * 12
        cam.rotation_euler = (-Vector(direction)).to_track_quat("-Z", "Y").to_euler()
        cam.data.ortho_scale = scale
        scene.render.resolution_x, scene.render.resolution_y = width, height
        scene.render.filepath = str(out / f"{prefix}-{name}.webp")
        bpy.ops.render.render(write_still=True)


def main():
    if not bpy.app.background:
        raise RuntimeError("Use background Blender to avoid replacing the open document.")
    renders = ROOT / "renders"
    renders.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="review14-", dir=renders))
    proof = "--render" in sys.argv
    baseline, cuts, objects, slots = snapshot(BASE)
    if proof:
        render(out, "13")
    current, new_cuts, new_objects, new_slots = snapshot(MODELS / "CSAW_14.blend")
    assert objects == new_objects and cuts == new_cuts
    assert np.array_equal(current, baseline)
    changed = {name for name in slots if slots[name] != new_slots[name]}
    assert changed == PANELS
    for name in changed:
        ob = bpy.data.objects[name]
        assert ob.parent.name == "05_Grip" and ob.data.uv_layers.active.name == "14 • Grip"
        assert new_slots[name] == ("14 • Grip / molded stipple",)
    result = {
        "blender": bpy.app.version_string, "objects": len(objects),
        "mesh_geometry_matches": sum(v[0] == "MESH" for v in objects.values()),
        "changed_material_slots": sorted(changed), "packed_png": check_images(),
        "modules": len(current[0]), "cuts": len(cuts), "frames": len(current),
        "max_matrix_error": float(np.max(np.abs(current - baseline))), "reimport": {},
    }
    if proof:
        render(out, "14")
    for suffix, count in [("", 917692), ("_Lite", 454474)]:
        path = MODELS / f"CSAW_14{suffix}.glb"
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=str(path), import_pack_images=True)
        # glTF time zero corresponds to the first authored frame in the .blend.
        start = min(a.frame_range[0] for a in bpy.data.actions)
        end = max(a.frame_range[1] for a in bpy.data.actions)
        assert end - start == 551
        error = float(np.max(np.abs(poses(int(start)) - baseline)))
        assert error < 1e-5, (path.name, error)
        meshes = [o.data for o in bpy.context.scene.objects if o.type == "MESH"]
        assert len(meshes) == 22 and sum(len(m.polygons) for m in meshes) == count
        assert len(bpy.data.images) == 6 and all(i.packed_file for i in bpy.data.images)
        result["reimport"][path.name] = {"triangles": count, "first_frame": int(start),
                                        "last_frame": int(end), "max_matrix_error": error}
        if proof:
            render(out, "14-lite" if suffix else "14-full", imported=True)
    report = json.dumps(result, ensure_ascii=False, indent=2)
    (out / "checks14.json").write_text(report + "\n", encoding="utf-8", newline="\n")
    print(report, "\nVerified", out)


if __name__ == "__main__":
    main()
