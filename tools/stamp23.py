"""Rebuild the V23 lower receiver graphics and pins from V22 in background Blender."""
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from artwork import (batch, embed_maps, evaluated_corners, load_glb, paint_mesh, replace_streams,
                     save_glb, surface_material)
from contour22 import keep_receiver
from finish23 import (BED, BOLT, EMBLEM, GROUP, HEAD, LEGEND, MAPS, PAINT, PINS, RING, SINGLE,
                      TICKS, TYPE, UV, export_uv, kind, make_maps, ordinal, project)
from switches21 import front_edges

MODELS = ROOT / "models"
BASE = MODELS / "CSAW_22.blend"
LOOKS = {
    EMBLEM: ("23 • Emblem / brushed graphite", 1, 1, 1),
    TYPE: ("23 • Legend / satin letters", 1, 1, 1),
    HEAD: ("23 • Pins / turned caps", 1, 1, 1),
    BED: ("23 • Pins / dark seats", 1, 1, 1),
    RING: ("23 • Mark / circle", 0.71, 0.95, 0.83),
    SINGLE: ("23 • Mark / single stroke", 1, 1, 0.31),
    TICKS: ("23 • Mark / paired groups", 0.56, 0.91, 0.94),
}
BORDERS = {
    "51 • Insignia / shade": ("23 • Insignia / dark outline", (0.016, 0.018, 0.021), 0.56, 0.52),
    "52 • Insignia / cut edge": ("23 • Insignia / glint", (0.12, 0.135, 0.142), 0.6, 0.445),
}


def objects():
    targets = {}
    previous = {v[0]: k for k, v in LOOKS.items()}
    for ob in bpy.data.objects[GROUP].children:
        if ob.name.startswith("05L • "):
            key = ob.data.materials[2].name
            key = previous.get(key, key)
            assert key in LEGEND
        elif ob.name.startswith(("Pin • ", "Lower • cross pin", "Lower • roll pin", "Lower • dimple", "Mark • ")):
            key = ob.data.materials[0].name
            key = previous.get(key, key)
            if key == BOLT:
                key = HEAD
            assert key in PINS + PAINT
        else:
            continue
        targets[ob] = key
    assert len(targets) == 42
    return targets


def refine(ob, key):
    if key in LEGEND:
        return
    k = kind(ob)
    side = np.sign(ob.matrix_world.translation.y)
    mods = ob.modifiers
    bevel, normals = mods
    assert bevel.type == "BEVEL" and normals.type == "WEIGHTED_NORMAL"
    # The original cap diagonals were limiting the bevel to different widths on each pin.
    clean = mods.new("23 • Remove cap diagonals", "DECIMATE")
    clean.decimate_type = "DISSOLVE"
    clean.angle_limit = 0.026
    clean.delimit = {"NORMAL"}
    mods.move(2, 0)
    bevel.loop_slide = False
    bevel.angle_limit = 0.81
    if key in PAINT:
        # Keep the original artwork in the side view, seated on the graphite panel.
        ob.delta_scale.y = 0.38
        depth = 0.1513 + (0.00026 if k == "safe slash" else 0.00009)
        ob.delta_location.y = depth * side - ob.matrix_world.translation.y
        bevel.segments = 2
        bevel.width = 0.00053
    else:
        row = ordinal(ob) % 4
        if k in {"head", "bed"}:
            if row == 1:
                # Centre both front caps on the exposed panel, outside the adjacent bevel.
                ob.delta_location.x = 0.0054
                ob.delta_location.z = 0.003
                ob.delta_scale.x = ob.delta_scale.z = 0.72
            if k == "bed":
                ob.delta_location.y = -side * (0.0063 if row == 1 else 0.0026)
                bevel.width = (0.0016, 0.0016, 0.00115, 0.00115)[row]
            else:
                if row == 1:
                    ob.delta_location.y = -side * 0.0063
                else:
                    ob.delta_location.y = -side * 0.0012
                bevel.width = (0.0042, 0.0041, 0.002, 0.0021)[row]
        else:
            bevel.width = {"cross pin": 0.00164, "roll pin": 0.00162, "dimple": 0.000355}[k]
        bevel.segments = 2 if k in {"bed", "dimple"} else 3
    tri = mods.new("23 • Stable triangles", "TRIANGULATE")
    tri.quad_method = tri.ngon_method = "BEAUTY"
    tri.keep_custom_normals = True


def lite_segments(targets):
    for ob, key in targets.items():
        if key in LEGEND:
            continue
        clean, bevel, _, _ = ob.modifiers
        # Keep a round silhouette in closeups of the larger pin heads.
        if kind(ob) not in {"head", "bed"}:
            clean.angle_limit = 0.175 if key in PINS else 0.098
        clean.delimit = {"NORMAL", "UV"}
        front_edges(ob, bevel)
        if key in PINS and kind(ob) not in {"bed", "dimple"}:
            bevel.segments = 2
        bevel.width *= 0.94
    bpy.context.view_layer.update()


def bolt_bounds(targets):
    """Six small pins originally shared a batch with the untouched sling inserts."""
    bounds = {}
    for ob in targets:
        if ob.data.materials[0].name != BOLT:
            continue
        xyz = np.array([ob.matrix_world @ v.co for v in ob.data.vertices])
        bounds[ob.name] = xyz.min(axis=0), xyz.max(axis=0)
    assert len(bounds) == 6
    return bounds


def corners(ob, pivot, dg):
    values = evaluated_corners(ob, pivot, dg, UV, export_uv)
    if ob.name.startswith("05L"):
        # Only the face receives the new atlas. Keep the existing lip and return geometry.
        faces = [f.material_index == 2 for f in ob.data.loop_triangles]
        return values.reshape(-1, 3, 8)[faces].reshape(-1, 8)
    return values


def materials(folder, targets):
    master = surface_material(folder, LOOKS[EMBLEM][0], MAPS, "23",
                              (0.022, 0.024, 0.027, 1), True)
    variants = {key: master if key == EMBLEM else master.copy() for key in LOOKS}
    for key, (name, tint, rough, metal) in LOOKS.items():
        mat = variants[key]
        mat.name = name
        tree = mat.node_tree
        shader = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
        gray = {EMBLEM: 0.067, TYPE: 0.114, HEAD: 0.06, BED: 0.016}.get(key, 0.46) * tint
        mat.diffuse_color = (gray, gray, gray, 1)
        for socket, factor, level in [("Base Color", tint, 500), ("Roughness", rough, 95), ("Metallic", metal, -25)]:
            if factor == 1:
                continue
            color = socket == "Base Color"
            node = tree.nodes.new("ShaderNodeVectorMath" if color else "ShaderNodeMath")
            node.operation = "SCALE" if color else "MULTIPLY"
            node.inputs["Scale" if color else 1].default_value = factor
            node.location = (-181, level)
            dest = shader.inputs[socket]
            tree.links.new(dest.links[0].from_socket, node.inputs[0])
            tree.links.new(node.outputs[0], dest)
    for key, (name, rgb, metal, rough) in BORDERS.items():
        # The V22 materials are also used outside the receiver.
        mat = variants[key] = bpy.data.materials[key].copy()
        mat.name = name
        mat.diffuse_color = (*rgb, 1)
        shader = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        shader.inputs["Base Color"].default_value = (*rgb, 1)
        shader.inputs["Metallic"].default_value = metal
        shader.inputs["Roughness"].default_value = rough
    for ob, key in targets.items():
        if key in LEGEND:
            for i, old in enumerate(BORDERS):
                assert ob.data.materials[i].name == old
                ob.data.materials[i] = variants[old]
        ob.data.materials[2 if key in LEGEND else 0] = variants[key]


def export_material(key, tex):
    if key in BORDERS:
        name, rgb, metal, rough = BORDERS[key]
        pbr = {"baseColorFactor": [*rgb, 1], "metallicFactor": metal, "roughnessFactor": rough}
        return {"name": name, "doubleSided": True, "pbrMetallicRoughness": pbr}
    name, tint, rough, metal = LOOKS[key]
    pbr = {"baseColorTexture": {"index": tex}, "baseColorFactor": [tint, tint, tint, 1],
           "metallicFactor": metal, "roughnessFactor": rough, "metallicRoughnessTexture": {"index": tex + 1}}
    return {"name": name, "doubleSided": True, "pbrMetallicRoughness": pbr, "normalTexture": {"index": tex + 2}}


def map_letters(data, blocks, primitive, samples):
    """Append planar UVs and tangents to the original indexed faces, keeping all glyph seams exact."""
    attr = primitive["attributes"]
    assert set(attr) == {"POSITION", "NORMAL"}

    def read(i, dtype):
        acc = data["accessors"][i]
        view = acc["bufferView"]
        assert not acc.get("byteOffset") and "byteStride" not in data["bufferViews"][view]
        return np.frombuffer(blocks[view], dtype).reshape(acc["count"], -1)

    ids = read(primitive["indices"], "<u2").ravel()
    pos = read(attr["POSITION"], "<f4")
    normal = read(attr["NORMAL"], "<f4")
    assert len(np.unique(ids)) == len(pos) and len(ids) == len(samples)
    assert np.max(np.abs(samples[:, :3] - pos[ids])) < 2e-7
    uv = np.empty((len(pos), 2), "<f4")
    uv[ids] = samples[:, 6:]
    assert np.array_equal(uv[ids], samples[:, 6:])
    # Each letter face uses the same planar axes. U increases along glTF +X on all four lines.
    assert np.all(normal[:, 0] == 0) and np.all(normal[:, 2] > 0.999)
    tangents = np.tile(np.array((1, 0, 0, 1), "<f4"), (len(pos), 1))
    for name, values in (("TEXCOORD_0", uv), ("TANGENT", tangents)):
        attr[name] = len(data["accessors"])
        data["accessors"].append({"bufferView": len(blocks), "componentType": 5126,
                                  "type": f"VEC{values.shape[1]}", "count": len(pos)})
        data["bufferViews"].append({"buffer": 0, "target": 34962})
        blocks.append(values.tobytes())


def build_glb(out, suffix, targets, bounds):
    data, blocks = load_glb(MODELS / f"CSAW_22{suffix}.glb")
    dg = bpy.context.evaluated_depsgraph_get()
    tex = embed_maps(data, blocks, out / "surface", MAPS)
    mats = data["materials"]
    mesh, = (m for m in data["meshes"] if m["name"] == GROUP)
    pivot = next(n["translation"] for n in data["nodes"] if n["name"] == GROUP)
    updated = set()
    for p in mesh["primitives"]:
        slot = p["material"]
        key = mats[slot]["name"]
        if key == BOLT:
            removed = keep_receiver(data, blocks, p, pivot, bounds, tuple(bounds))
            assert removed == 4584
            updated.add(key)
            continue
        if key not in LOOKS and key not in BORDERS:
            continue
        assert key not in updated and "targets" not in p
        updated.add(key)
        if key in LOOKS:
            parts = [ob for ob, group in targets.items() if group == key]
            if key in LEGEND:
                map_letters(data, blocks, p, np.vstack([corners(o, pivot, dg) for o in parts]))
            else:
                replace_streams(data, blocks, p, batch(parts, pivot, dg, corners))
        if any(m is not mesh and any(q["material"] == slot for q in m["primitives"]) for m in data["meshes"]):
            slot = p["material"] = len(mats)
            mats.append({})
        mats[slot] = export_material(key, tex)
    assert updated == LOOKS.keys() | BORDERS.keys() | {BOLT}
    root = next(n for n in data["nodes"] if n["name"] == "CSAW")
    root["extras"]["purpose"] = bpy.data.objects["CSAW"]["purpose"]
    data["asset"]["generator"] += " + CSAW stamp23"
    save_glb(out / f"CSAW_23{suffix}.glb", data, blocks)


def save_project(out):
    bpy.context.scene.name = "CSAW   /   23"
    bpy.data.objects["CSAW"]["purpose"] = "CSAW 23 · receiver lettering and pins · exterior game art"
    note = bpy.data.texts["00 • 开始审阅"]
    previous = note.as_string()
    note.clear()
    note.write("CSAW　/　23　机匣铭文与销钉　·　待评审\n"
               "在 03 组搜索 05L 看圆徽和四行铭文，搜索 Pin • head 看两侧销钉。\n"
               "第 1 帧从侧面看字面与暗边，转到另一侧检查销钉的反光和浅色标记。\n"
               "离线对照页在项目的 viewer/stamp.html。\n\n" + previous)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                view = area.spaces.active.region_3d
                view.view_location = Vector((0.405, -0.167, -0.379))
                view.view_rotation = Vector((0.093, -1, 0.134)).to_track_quat("-Z", "Y")
                view.view_distance = 1.5
                view.view_perspective = "ORTHO"
    bpy.context.view_layer.objects.active = bpy.data.objects["05L • 02  Arc monogram"]
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "CSAW_23.blend"), compress=True, relative_remap=False)


def main():
    if not bpy.app.background:
        raise RuntimeError("Use background Blender to avoid replacing the open document.")
    renders = ROOT / "renders"
    renders.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="stamp23-", dir=renders))
    folder = out / "surface"
    folder.mkdir()
    bpy.ops.wm.open_mainfile(filepath=str(BASE), use_scripts=False)
    bpy.context.scene.frame_set(1)
    targets = objects()
    bounds = bolt_bounds(targets)
    for ob, key in targets.items():
        refine(ob, key)
    bpy.context.view_layer.update()
    for ob in targets:
        paint_mesh(ob, UV, project)
    bpy.context.view_layer.update()
    make_maps(folder, targets, bpy.context.evaluated_depsgraph_get())
    materials(folder, targets)
    save_project(out)
    build_glb(out, "", targets, bounds)
    lite_segments(targets)
    build_glb(out, "_Lite", targets, bounds)
    print("Rebuilt artwork", out)


if __name__ == "__main__":
    main()
