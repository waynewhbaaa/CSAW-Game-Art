"""Build V20 from the V19 game artwork. Run with background Blender and one thread."""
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
from finish20 import BLADE, HANDLE, MAPS, TRIGGER, export_uv, make_maps, piece, project

MODELS = ROOT / "models"
UV = "20 • Trigger and handle"
# Material keys in V19 mapped to new names and linear tint, roughness and metallic multipliers.
LOOKS = {
    (TRIGGER, "22 • Bolt black"): ("20 • Trigger / burnished curve", 1, 1, 1),
    (HANDLE, "25 • Forging / bead blast"): ("20 • Handle / brushed spine", 0.86, 0.95, 0.92),
    (HANDLE, "03 • Carbon black"): ("20 • Handle / charcoal wings", 1, 1, 0.92),
    (HANDLE, "02 • Smoked aluminium"): ("20 • Handle / smoked bridge", 1, 0.93, 1),
    (HANDLE, "22 • Bolt black"): ("20 • Handle / dark lip", 0.54, 1, 0.65),
    (HANDLE, "04 • Parkerized steel"): ("20 • Handle / satin ridges", 0.92, 0.93, 1),
}
INK = (HANDLE, "24 • Laser etch / cool grey")
PLAIN = {INK, (HANDLE, "05 • Recess")}
LABEL = "20 • Handle / grey marking"
PRINT_COLOR = (0.162, 0.177, 0.181, 1)


def objects():
    reverse = {(key[0], slot[0]): key for key, slot in LOOKS.items()}
    reverse[HANDLE, LABEL] = INK
    result = {}
    for ob in sorted(bpy.context.scene.objects, key=lambda o: o.name):
        if not ob.parent or ob.parent.name not in (HANDLE, TRIGGER):
            continue
        assert len(ob.material_slots) == 1
        key = ob.parent.name, ob.data.materials[0].name
        result[ob] = reverse.get(key, key)
    assert set(result.values()) == LOOKS.keys() | PLAIN
    return result


def round_curve(ob):
    """Soften the bends across the curved face without subdividing the flat sides or the tip."""
    mesh = ob.data
    mask = mesh.attributes.new("20 • Curve bends", "FLOAT", "EDGE")
    for edge, field in zip(mesh.edges, mask.data, strict=True):
        a, b = (ob.matrix_world @ mesh.vertices[i].co for i in edge.vertices)
        if abs(a.y - b.y) > 0.05 and -0.741 < (a.z + b.z) / 2 < -0.55:
            field.value = 1
    rounding = ob.modifiers.new("20 • Curve transition", "BEVEL")
    rounding.limit_method = "WEIGHT"
    rounding.edge_weight = mask.name
    rounding.loop_slide = False
    rounding.width = 0.0151
    rounding.segments = 3
    ob.modifiers.move(len(ob.modifiers) - 1, 2)


def refine(ob):
    k = piece(ob)
    mods = ob.modifiers
    # Very short edges in the source clamp the bevel unevenly on opposite sides.
    if mods:
        bevel, normals = mods
        assert bevel.type == "BEVEL" and normals.type == "WEIGHTED_NORMAL"
        bevel.loop_slide = False
        bevel.angle_limit = 0.77 if ob.name == BLADE else 0.87
        bevel.segments = 3 if k in {"swept wing", "bridge", "shoulder", "spine"} else 2
        if ob.name == BLADE:
            bevel.segments = 4
            bevel.width *= 0.75
            mods.remove(normals)
        elif k in {"swept wing", "flutes", "Socket head"}:
            bevel.use_clamp_overlap = False
            bevel.width = {"swept wing": 0.00395, "flutes": 0.0012, "Socket head": 0.00056}[k]
        else:
            bevel.width *= 0.85
    weld = mods.new("20 • Join short edges", "WELD")
    weld.merge_threshold = {"curved blade": 0.00175, "swept wing": 0.00083, "shoulder": 0.00155,
                            "spine": 0.00155}.get(k, 0.00023)
    mods.move(len(mods) - 1, 0)
    clean = mods.new("20 • Simplify planar faces", "DECIMATE")
    clean.decimate_type = "DISSOLVE"
    clean.angle_limit = 0.012 if ob.name == BLADE else 0.033
    clean.delimit = {"NORMAL"}
    mods.move(len(mods) - 1, 1)
    if ob.name == BLADE:
        round_curve(ob)
    tri = mods.new("20 • Final triangles", "TRIANGULATE")
    tri.quad_method = tri.ngon_method = "BEAUTY"
    tri.keep_custom_normals = True


def prepare():
    bpy.ops.wm.open_mainfile(filepath=str(MODELS / "CSAW_19.blend"), use_scripts=False)
    bpy.context.scene.frame_set(1)
    targets = objects()
    for ob, key in targets.items():
        if ob.type == "MESH":
            refine(ob)
        if key == INK:
            ob.delta_location = (-0.00395, 0.00041, -0.00072)
        if piece(ob) in {"Seat", "Socket head", "Recess"}:
            # Keep both dark circular accents clear of the angular recesses beneath them.
            ob.delta_location = (-0.015, 0.008 * np.sign(ob.matrix_world.translation.y), 0)
    bpy.context.view_layer.update()
    for ob, key in targets.items():
        if key in LOOKS:
            paint_mesh(ob, UV, project)
    bpy.context.view_layer.update()
    return targets


def lite_segments(targets):
    """Spend triangles on the curved silhouette and the outline of the two wings."""
    for ob in targets:
        if ob.type != "MESH":
            continue
        k = piece(ob)
        for mod in list(ob.modifiers):
            if mod.type == "BEVEL":
                if ob.name == BLADE:
                    if mod.limit_method == "WEIGHT":
                        mod.segments = 2
                        mod.width = 0.0137
                    else:
                        mod.segments = 1
                        mod.width *= 0.78
                elif k in {"swept wing", "bridge", "shoulder"}:
                    mod.segments = 1
                else:
                    ob.modifiers.remove(mod)
            elif mod.type == "DECIMATE" and ob.name != BLADE:
                mod.delimit = {"NORMAL", "UV"}
                mod.angle_limit = {"flutes": 0.36, "swept wing": 0.14, "shoulder": 0.18,
                                   "Socket head": 0.27, "Seat": 0.19, "Recess": 0.51}.get(k, 0.39)
    bpy.context.view_layer.update()


def corners(ob, pivot, dg):
    return evaluated_corners(ob, pivot, dg, UV, export_uv)


def plain_corners(ob, pivot, dg):
    return evaluated_corners(ob, pivot, dg)


def materials(folder, targets):
    master = surface_material(folder, LOOKS[TRIGGER, "22 • Bolt black"][0], MAPS, "20",
                              (0.022, 0.024, 0.027, 1), True)
    variants = {key: master.copy() for key in list(LOOKS)[1:]}
    variants[next(iter(LOOKS))] = master
    for key, (name, tint, rough, metal) in LOOKS.items():
        mat = variants[key]
        mat.name = name
        tree = mat.node_tree
        shader = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
        mat.diffuse_color = (0.022 * tint, 0.024 * tint, 0.027 * tint, 1)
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
    ink = variants[INK] = bpy.data.materials.new(LABEL)
    shader = next(n for n in ink.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    ink.diffuse_color = shader.inputs["Base Color"].default_value = PRINT_COLOR
    ink.roughness = shader.inputs["Roughness"].default_value = 0.61
    for ob, key in targets.items():
        if key in variants:
            ob.data.materials[0] = variants[key]


def export_material(key, tex):
    if key == INK:
        pbr = {"baseColorFactor": list(PRINT_COLOR), "metallicFactor": 0, "roughnessFactor": 0.61}
        return {"name": LABEL, "doubleSided": True, "pbrMetallicRoughness": pbr}
    name, tint, rough, metal = LOOKS[key]
    pbr = {"baseColorTexture": {"index": tex}, "baseColorFactor": [tint, tint, tint, 1],
           "metallicFactor": metal, "roughnessFactor": rough, "metallicRoughnessTexture": {"index": tex + 1}}
    return {"name": name, "doubleSided": True, "pbrMetallicRoughness": pbr, "normalTexture": {"index": tex + 2}}


def build_glb(out, suffix, targets):
    data, blocks = load_glb(MODELS / f"CSAW_19{suffix}.glb")
    dg = bpy.context.evaluated_depsgraph_get()
    tex = embed_maps(data, blocks, out / "surface", MAPS)
    mats = data["materials"]
    replaced = set()
    for mesh in data["meshes"]:
        group = mesh["name"]
        if group not in {TRIGGER, HANDLE}:
            continue
        pivot = next(n["translation"] for n in data["nodes"] if n["name"] == group)
        for p in mesh["primitives"]:
            slot = p["material"]
            key = group, mats[slot]["name"]
            if key not in LOOKS and key not in PLAIN:
                continue
            assert key not in replaced and "targets" not in p
            replaced.add(key)
            parts = [ob for ob, k in targets.items() if k == key]
            arrays = batch(parts, pivot, dg, corners if key in LOOKS else plain_corners)
            replace_streams(data, blocks, p, arrays)
            if key not in LOOKS and key != INK:
                continue
            if any(m is not mesh and any(q["material"] == slot for q in m["primitives"]) for m in data["meshes"]):
                slot = p["material"] = len(mats)
                mats.append({})
            mats[slot] = export_material(key, tex)
    assert replaced == LOOKS.keys() | PLAIN
    root = next(n for n in data["nodes"] if n["name"] == "CSAW")
    root["extras"]["purpose"] = bpy.data.objects["CSAW"]["purpose"]
    data["asset"]["generator"] += " + CSAW controls20"
    save_glb(out / f"CSAW_20{suffix}.glb", data, blocks)


def save_project(out):
    bpy.context.scene.name = "CSAW   /   20"
    bpy.data.objects["CSAW"]["purpose"] = "CSAW 20 · trigger and charging handle · exterior game art"
    note = bpy.data.texts["00 • 开始审阅"]
    previous = note.as_string()
    note.clear()
    note.write("CSAW　/　20　扳机与拉机柄　·　待评审\n"
               "第 1 帧看 19 组扳机的弧面与两侧亮边，第 254 帧看它与护圈的关系。\n"
               "第 185 帧从上方看 11 组拉机柄两翼的凹区、窄棱与中央字样。\n"
               "离线对照页在项目的 viewer/controls.html。\n\n" + previous)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                view = area.spaces.active.region_3d
                view.view_location = Vector((1.01, 0, -0.201))
                view.view_rotation = Vector((0.34, 1, 0.36)).to_track_quat("-Z", "Y")
                view.view_distance = 1.985
                view.view_perspective = "ORTHO"
    bpy.context.view_layer.objects.active = bpy.data.objects[BLADE]
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "CSAW_20.blend"), compress=True, relative_remap=False)


def main():
    if not bpy.app.background:
        raise RuntimeError("Use background Blender to avoid replacing the open document.")
    renders = ROOT / "renders"
    renders.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="controls20-", dir=renders))
    folder = out / "surface"
    folder.mkdir()
    targets = prepare()
    make_maps(folder, [o for o, key in targets.items() if key in LOOKS], bpy.context.evaluated_depsgraph_get())
    materials(folder, targets)
    save_project(out)
    build_glb(out, "", targets)
    lite_segments(targets)
    build_glb(out, "_Lite", targets)
    print("Rebuilt artwork", out)


if __name__ == "__main__":
    main()
