"""Build the V22 release button and guard artwork from V21 in background Blender."""
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from artwork import (batch, embed_maps, evaluated_corners, load_glb, replace_streams,
                     save_glb, surface_material)
from finish22 import BARS, CAP, GROUP, GUARD, LEVER, MAPS, PAD, PLATE, TRIM, export_uv, make_maps, project
from switches21 import front_edges

MODELS = ROOT / "models"
BASE = MODELS / "CSAW_21.blend"
FINISH = "22 • Contour / release and guard"
UV = "22 • Release and guard"
SOURCES = {
    "03 • Carbon black": (LEVER, PAD),
    "22 • Bolt black": (CAP,),
    "16 • Black / satin graphite": (GUARD, PLATE),
    "16 • Black / cool trim": (TRIM, BARS),
}


def objects():
    targets = [bpy.data.objects[name] for names in SOURCES.values() for name in names]
    assert all(ob.parent.name == GROUP and ob.type == "MESH" and len(ob.material_slots) == 1 for ob in targets)
    return targets


def source_bounds():
    """Measure the original seven pieces before changing the border of the button."""
    result = {}
    for material, names in SOURCES.items():
        for name in names:
            ob = bpy.data.objects[name]
            assert ob.data.materials[0].name == material
            points = np.array([ob.matrix_world @ v.co for v in ob.data.vertices])
            result[name] = points.min(axis=0), points.max(axis=0)
    return result


def separate(points, pivot, bounds, names):
    """Find whole connected pieces in the four shared batches, joining coincident UV splits."""
    world = (points + pivot)[:, [0, 2, 1]] * (1, -1, 1)
    vertices, ids = np.unique(world, axis=0, return_inverse=True)
    faces = ids.reshape(-1, 3)
    selected = {}
    for name in names:
        lo, hi = bounds[name]
        inside = np.all((vertices >= lo - 1e-5) & (vertices <= hi + 1e-5), axis=1)
        # Adjacent receiver faces can enter the box. Discard every connected piece that leaves it.
        while True:
            corners_in = inside[faces]
            boundary = corners_in.any(axis=1) & ~corners_in.all(axis=1)
            if not boundary.any():
                break
            inside[faces[boundary]] = False
        selected[name] = inside[faces[:, 0]]
        assert selected[name].any(), name
        assert np.allclose(vertices[inside].min(axis=0), lo, rtol=0, atol=2e-5), name
        assert np.allclose(vertices[inside].max(axis=0), hi, rtol=0, atol=2e-5), name
    assert np.max(sum(selected.values())) == 1
    return selected


def keep_receiver(data, blocks, primitive, pivot, bounds, names):
    """Compact only the affected streams, retaining each other triangle and its original attributes."""
    def unpack(i, dtype):
        acc = data["accessors"][i]
        view = data["bufferViews"][acc["bufferView"]]
        assert not acc.get("byteOffset") and "byteStride" not in view
        assert acc["componentType"] == (5123 if dtype == "<u2" else 5126)
        return np.frombuffer(blocks[acc["bufferView"]], dtype).reshape(acc["count"], -1)

    def write(i, values):
        acc = data["accessors"][i]
        acc["count"] = len(values)
        blocks[acc["bufferView"]] = values.tobytes()

    keys = primitive["attributes"]
    positions = unpack(keys["POSITION"], "<f4")
    idx = unpack(primitive["indices"], "<u2").ravel()
    selected = separate(positions[idx], pivot, bounds, names)
    keep = ~np.logical_or.reduce(list(selected.values()))
    assert keep.any() and "targets" not in primitive
    used, remap = np.unique(idx.reshape(-1, 3)[keep].ravel(), return_inverse=True)
    write(primitive["indices"], remap.astype("<u2"))
    for key, i in keys.items():
        values = unpack(i, "<f4")[used]
        write(i, values)
        if key == "POSITION":
            data["accessors"][i].update(min=values.min(axis=0).tolist(), max=values.max(axis=0).tolist())
    return int((~keep).sum())


def append_surface(data, blocks, mesh, arrays, tex):
    """The seven pieces share one material and add just one primitive to the lower receiver."""
    def allocate(indices=False):
        index = len(data["accessors"])
        data["accessors"].append({"bufferView": len(blocks), "componentType": 5123 if indices else 5126,
                                  "type": "SCALAR" if indices else "VEC3"})
        data["bufferViews"].append({"buffer": 0, "target": 34963 if indices else 34962})
        blocks.append(b"")
        return index

    p = {"attributes": {"POSITION": allocate(), "NORMAL": allocate()}, "indices": allocate(True),
         "material": len(data["materials"]), "extras": {"artZone": "lower"}}
    pbr = {"baseColorTexture": {"index": tex}, "metallicRoughnessTexture": {"index": tex + 1}}
    data["materials"].append({"name": FINISH, "doubleSided": True, "pbrMetallicRoughness": pbr,
                              "normalTexture": {"index": tex + 2}})
    mesh["primitives"].append(p)
    replace_streams(data, blocks, p, arrays)


def build_glb(out, suffix, targets, bounds):
    data, blocks = load_glb(MODELS / f"CSAW_21{suffix}.glb")
    dg = bpy.context.evaluated_depsgraph_get()
    mesh, = (m for m in data["meshes"] if m["name"] == GROUP)
    pivot = next(n["translation"] for n in data["nodes"] if n["name"] == GROUP)
    replaced = 0
    for primitive in mesh["primitives"]:
        slot = data["materials"][primitive["material"]]["name"]
        if slot in SOURCES:
            replaced += keep_receiver(data, blocks, primitive, pivot, bounds, SOURCES[slot])
    assert replaced == (3492 if suffix else 5456), replaced
    tex = embed_maps(data, blocks, out / "surface", MAPS)
    append_surface(data, blocks, mesh, batch(targets, pivot, dg, corners), tex)
    root = next(n for n in data["nodes"] if n["name"] == "CSAW")
    root["extras"]["purpose"] = bpy.data.objects["CSAW"]["purpose"]
    data["asset"]["generator"] += " + CSAW contour22"
    save_glb(out / f"CSAW_22{suffix}.glb", data, blocks)


def refine(ob):
    """Round the profile first, then the two side rims. Keep the underlying outlines editable."""
    mods = ob.modifiers
    k = ob.name.split(" • ")[1]
    for m in list(mods):
        if m.type in {"DECIMATE", "WELD"}:
            mods.remove(m)
    bevel, normals = mods
    assert bevel.type == "BEVEL" and normals.type == "WEIGHTED_NORMAL"
    bevel.loop_slide = False
    bevel.angle_limit = 0.83
    bevel.segments = 2 if k == "grooves" else 3
    bevel.width = {"fence": 0.0057, "lever": 0.0045, "pivot": 0.0054, "rear fence": 0.0072,
                   "pad": 0.0055, "grooves": 0.00175, "lower arc": 0.0092}[k]
    weld = mods.new("22 • Join short edges", "WELD")
    weld.merge_threshold = {"lower arc": 0.0043, "rear fence": 0.001, "fence": 0.002}.get(k, 0.0002)
    mods.move(len(mods) - 1, 0)
    clean = mods.new("22 • Planar cleanup", "DECIMATE")
    clean.decimate_type = "DISSOLVE"
    clean.angle_limit = 0.027
    clean.delimit = {"NORMAL"}
    mods.move(len(mods) - 1, 1)
    if k == "lower arc":
        mods.remove(normals)
        mesh = ob.data
        mask = mesh.attributes.new("22 • Profile bends", "FLOAT", "EDGE")
        for edge, weight in zip(mesh.edges, mask.data, strict=True):
            a, b = (ob.matrix_world @ mesh.vertices[i].co for i in edge.vertices)
            if abs(a.y - b.y) > 0.12 and (0.352 < a.x < 0.83 and a.z < -0.571 or 0.3 < a.x < 0.32 and a.z < -0.813):
                weight.value = 0.76 if a.z > -0.598 or a.x < 0.32 else 1
        rounding = mods.new("22 • Smooth inner and outer arcs", "BEVEL")
        rounding.limit_method = "WEIGHT"
        rounding.edge_weight = mask.name
        rounding.loop_slide = False
        rounding.width = 0.0207
        rounding.segments = 3
        mods.move(len(mods) - 1, 2)
    if k == "grooves":
        # Centre the eight existing strokes within the flat portion of the pad.
        ob.delta_scale = (0.904, 0.938, 0.978)
        ob.delta_location = (0, -0.00032, 0.0032)
    elif ob.name == CAP:
        ob.delta_scale = (0.9, 1, 0.9)
        ob.delta_location.z = -0.0235
    elif ob.name == LEVER:
        ob.delta_scale.x = 0.93
        ob.delta_location = (-0.0105, 0, -0.0295)
    elif ob.name == TRIM:
        # Round the outside corner with an even patch so its bevel UVs do not collapse.
        bevel.miter_outer = "MITER_ARC"
        bevel.segments = 4
        # Only the top lip of the L-shaped backing overlaps the neighbouring moving ornament.
        group = ob.vertex_groups.new(name="22 • Backing lip")
        ids = [v.index for v in ob.data.vertices if -0.398 < (ob.matrix_world @ v.co).z < -0.36]
        assert ids
        group.add(ids, 1.0, "REPLACE")
        lower = mods.new("22 • Clear paddle silhouette", "DISPLACE")
        lower.direction = "Z"
        lower.mid_level = 0
        lower.strength = -0.027
        lower.vertex_group = group.name
        mods.move(len(mods) - 1, 0)
    tri = mods.new("22 • Final triangles", "TRIANGULATE")
    tri.quad_method = tri.ngon_method = "BEAUTY"
    tri.keep_custom_normals = True


def lite_segments(targets):
    """Keep the two curved edges, using a single bevel around the pad and its face."""
    for ob in targets:
        k = ob.name.split(" • ")[1]
        for mod in list(ob.modifiers):
            if mod.type == "BEVEL":
                if mod.limit_method == "WEIGHT":
                    mod.segments = 2
                elif k == "lower arc":
                    mod.segments = 1
                    mod.width *= 0.83
                else:
                    front_edges(ob, mod)
                    mod.width *= 0.88
            elif mod.type == "DECIMATE" and k != "lower arc":
                mod.angle_limit = {"pivot": 0.107, "lever": 0.26, "pad": 0.225}.get(k, 0.136)
                mod.delimit = {"NORMAL", "UV"}
    bpy.context.view_layer.update()


def paint(ob):
    """Keep the existing receiver UV set where present, and use the new one for rendering."""
    mesh = ob.data
    assert mesh.users == 1 and UV not in mesh.uv_layers
    layer = mesh.uv_layers.new(name=UV, do_init=False)
    mesh.uv_layers.active_index = len(mesh.uv_layers) - 1
    layer.active_render = True
    pos = np.array([ob.matrix_world @ v.co for v in mesh.vertices])
    if ob.name == TRIM:
        # Project the same deformed lip used by the editable displacement modifier.
        shift = ob.modifiers[0]
        assert shift.type == "DISPLACE"
        group = ob.vertex_groups[shift.vertex_group].index
        mask = [any(g.group == group for g in v.groups) for v in mesh.vertices]
        pos[mask, 2] += shift.strength
    ids = np.array([loop.vertex_index for loop in mesh.loops])
    normals = np.array([ob.matrix_world.to_3x3() @ p.normal for p in mesh.polygons])
    uv = project(ob, pos[ids], np.repeat(normals, [p.loop_total for p in mesh.polygons], axis=0))
    uv[:, 1] = 1 - uv[:, 1]
    layer.data.foreach_set("uv", uv.ravel())
    mesh.update()


def corners(ob, pivot, depsgraph):
    return evaluated_corners(ob, pivot, depsgraph, UV, export_uv)


def save_project(out):
    bpy.context.scene.name = "CSAW   /   22"
    bpy.data.objects["CSAW"]["purpose"] = "CSAW 22 · release button and guard · exterior game art"
    note = bpy.data.texts["00 • 开始审阅"]
    previous = note.as_string()
    note.clear()
    note.write("CSAW　/　22　弹匣释放钮与扳机护圈　·　待评审\n"
               "两处都在 03 组。第 1 帧看释放钮的八道横纹，转到另一侧看横片与圆饰。\n"
               "第 254 和 337 帧从斜上方看护圈内弧，从下方看外沿。保留原分镜和动画。\n"
               "离线对照页在项目的 viewer/contour.html。\n\n" + previous)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                view = area.spaces.active.region_3d
                view.view_location = Vector((0.521, 0.085, -0.571))
                view.view_rotation = Vector((0.32, 1, 0.198)).to_track_quat("-Z", "Y")
                view.view_distance = 1.06
                view.view_perspective = "ORTHO"
    bpy.context.view_layer.objects.active = bpy.data.objects[PAD]
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "CSAW_22.blend"), compress=True, relative_remap=False)


def main():
    if not bpy.app.background:
        raise RuntimeError("Use background Blender to avoid replacing the open document.")
    renders = ROOT / "renders"
    renders.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="contour22-", dir=renders))
    folder = out / "surface"
    folder.mkdir()
    bpy.ops.wm.open_mainfile(filepath=str(BASE), use_scripts=False)
    bpy.context.scene.frame_set(1)
    targets = objects()
    bounds = source_bounds()
    for ob in targets:
        refine(ob)
    bpy.context.view_layer.update()
    for ob in targets:
        paint(ob)
    bpy.context.view_layer.update()
    make_maps(folder, targets, bpy.context.evaluated_depsgraph_get())
    material = surface_material(folder, FINISH, MAPS, "22", (0.025, 0.028, 0.032, 1), True)
    for ob in targets:
        ob.data.materials[0] = material
    save_project(out)
    build_glb(out, "", targets, bounds)
    lite_segments(targets)
    build_glb(out, "_Lite", targets, bounds)
    print("Rebuilt artwork", out)


if __name__ == "__main__":
    main()
