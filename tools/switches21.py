"""Build V21 from the V20 game artwork. Run with background Blender and one thread."""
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
from finish21 import MAPS, PADDLE, SELECTOR, export_uv, make_maps, piece, project

MODELS = ROOT / "models"
UV = "21 • Selector and paddle"
# V20 material keys and their new surface names, linear tint, roughness and metallic factors.
LOOKS = {
    (SELECTOR, "03 • Carbon black"): ("21 • Selector / charcoal body", 0.90, 1, 0.95),
    (SELECTOR, "22 • Bolt black"): ("21 • Selector / dark rings", 0.86, 0.95, 1),
    (SELECTOR, "25 • Forging / bead blast"): ("21 • Selector / inset", 1, 1, 0.96),
    (SELECTOR, "04 • Parkerized steel"): ("21 • Selector / brushed ribs", 1, 0.94, 1),
    (SELECTOR, "15 • Screen ink"): ("21 • Selector / ivory dash", 1, 1, 0),
    (PADDLE, "03 • Carbon black"): ("21 • Paddle / rolled rim", 0.92, 1, 0.96),
    (PADDLE, "22 • Bolt black"): ("21 • Paddle / graphite field", 0.88, 1, 0.88),
    (PADDLE, "02 • Smoked aluminium"): ("21 • Paddle / smoked strip", 1, 0.93, 1),
    (PADDLE, "04 • Parkerized steel"): ("21 • Paddle / satin bars", 1, 0.95, 1),
}
PLAIN = {(SELECTOR, "05 • Recess")}


def objects():
    reverse = {(key[0], slot[0]): key for key, slot in LOOKS.items()}
    result = {}
    for ob in sorted(bpy.context.scene.objects, key=lambda o: o.name):
        if not ob.parent or ob.parent.name not in (SELECTOR, PADDLE):
            continue
        assert ob.type == "MESH" and len(ob.material_slots) == 1
        key = ob.parent.name, ob.data.materials[0].name
        result[ob] = reverse.get(key, key)
    assert set(result.values()) == LOOKS.keys() | PLAIN
    return result


def refine(ob):
    """Clear short edges before rounding the rims, leaving the editable base meshes intact."""
    k = piece(ob)
    mods = ob.modifiers
    if mods:
        bevel, normals = mods
        assert bevel.type == "BEVEL" and normals.type == "WEIGHTED_NORMAL"
        bevel.loop_slide = False
        bevel.angle_limit = 0.87
        bevel.use_clamp_overlap = False
        bevel.segments = 2 if k in {"Seat", "Socket head", "index", "traction", "serrations"} else 3
        bevel.width = {
            "pointer": 0.00316, "handle": 0.00168, "traction": 0.00143, "index": 0.0007,
            "stepped drum": 0.00334, "Socket head": 0.00071, "Seat": 0.00048, "neck rib": 0.00178,
            "pin": 0.00172, "pivot": 0.003, "raised face": 0.00165, "serrations": 0.00146,
            "stem": 0.0038, "thumb plate": 0.0051,
        }[k]
    weld = mods.new("21 • Join short edges", "WELD")
    weld.merge_threshold = {"pointer": 0.00095, "handle": 0.0011, "thumb plate": 0.0013,
                            "stem": 0.00076}.get(k, 0.00018)
    mods.move(len(mods) - 1, 0)
    clean = mods.new("21 • Simplify planar faces", "DECIMATE")
    clean.decimate_type = "DISSOLVE"
    clean.angle_limit = 0.022
    clean.delimit = {"NORMAL"}
    mods.move(len(mods) - 1, 1)
    tri = mods.new("21 • Final triangles", "TRIANGULATE")
    tri.quad_method = tri.ngon_method = "BEAUTY"
    tri.keep_custom_normals = True


def prepare():
    bpy.ops.wm.open_mainfile(filepath=str(MODELS / "CSAW_20.blend"), use_scripts=False)
    bpy.context.scene.frame_set(1)
    targets = objects()
    for ob in targets:
        k = piece(ob)
        side = np.sign(ob.matrix_world.translation.y)
        # Leave a dark margin around the painted dash and both sets of raised ridges.
        if k == "index":
            ob.delta_scale = (0.858, 0.4, 0.794)
            ob.delta_location = (-0.00068, -0.00085 * side, 0)
        elif k == "traction":
            ob.delta_scale = (1, 0.89, 0.887)
            ob.delta_location = (-0.00224, -0.00038 * side, 0.00038)
        elif k == "serrations":
            ob.delta_scale = (0.968, 0.904, 0.977)
            ob.delta_location = (-0.00045, 0.00033, -0.00073)
        refine(ob)
    bpy.context.view_layer.update()
    for ob, key in targets.items():
        if key in LOOKS:
            paint_mesh(ob, UV, project)
    bpy.context.view_layer.update()
    return targets


def front_edges(ob, bevel):
    """Let the flat sides govern the normals across the single visible bevel."""
    mesh = ob.data
    weight = mesh.attributes.new("21 • Outer edge", "FLOAT", "EDGE")
    side = np.sign(ob.matrix_world.translation.y)
    for e, field in zip(mesh.edges, weight.data, strict=True):
        if e.use_edge_sharp and all(mesh.vertices[i].co.y * side > 0 for i in e.vertices):
            field.value = 1
            e.use_edge_sharp = False
    bevel.limit_method = "WEIGHT"
    bevel.edge_weight = weight.name
    bevel.segments = 1
    bevel.harden_normals = False
    bevel.face_strength_mode = "FSTR_AFFECTED"
    normals, = (m for m in ob.modifiers if m.type == "WEIGHTED_NORMAL")
    normals.use_face_influence = True


def lite_segments(targets):
    """Spend single bevels on the visible rims, including all twenty raised strokes."""
    angles = {
        "pointer": 0.14, "handle": 0.14, "thumb plate": 0.14, "raised face": 0.21, "stem": 0.21,
        "traction": 0.48, "serrations": 0.48, "index": 0.45, "Socket head": 0.26, "Seat": 0.26,
        "stepped drum": 0.14, "pin": 0.21, "pivot": 0.14, "Recess": 0.43,
    }
    for ob in targets:
        k = piece(ob)
        for mod in list(ob.modifiers):
            if mod.type == "BEVEL":
                if k in {"index", "Seat", "Socket head", "pivot"}:
                    ob.modifiers.remove(mod)
                else:
                    front_edges(ob, mod)
            elif mod.type == "DECIMATE":
                mod.delimit = {"NORMAL", "UV"}
                mod.angle_limit = angles.get(k, 0.32)
    bpy.context.view_layer.update()


def corners(ob, pivot, dg):
    return evaluated_corners(ob, pivot, dg, UV, export_uv)


def plain_corners(ob, pivot, dg):
    return evaluated_corners(ob, pivot, dg)


def materials(folder, targets):
    master = surface_material(folder, LOOKS[SELECTOR, "03 • Carbon black"][0], MAPS, "21",
                              (0.022, 0.024, 0.027, 1), True)
    variants = {key: master.copy() for key in list(LOOKS)[1:]}
    variants[next(iter(LOOKS))] = master
    for key, (name, tint, rough, metal) in LOOKS.items():
        mat = variants[key]
        mat.name = name
        tree = mat.node_tree
        shader = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
        mat.diffuse_color = ((0.46, 0.45, 0.42, 1) if not metal else
                             (0.022 * tint, 0.024 * tint, 0.027 * tint, 1))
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
    for ob, key in targets.items():
        if key in variants:
            ob.data.materials[0] = variants[key]


def export_material(key, tex):
    name, tint, rough, metal = LOOKS[key]
    pbr = {"baseColorTexture": {"index": tex}, "baseColorFactor": [tint, tint, tint, 1],
           "metallicFactor": metal, "roughnessFactor": rough, "metallicRoughnessTexture": {"index": tex + 1}}
    return {"name": name, "doubleSided": True, "pbrMetallicRoughness": pbr, "normalTexture": {"index": tex + 2}}


def build_glb(out, suffix, targets):
    data, blocks = load_glb(MODELS / f"CSAW_20{suffix}.glb")
    dg = bpy.context.evaluated_depsgraph_get()
    tex = embed_maps(data, blocks, out / "surface", MAPS)
    mats = data["materials"]
    replaced = set()
    for mesh in data["meshes"]:
        group = mesh["name"]
        if group not in {SELECTOR, PADDLE}:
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
            if key not in LOOKS:
                continue
            if any(m is not mesh and any(q["material"] == slot for q in m["primitives"]) for m in data["meshes"]):
                slot = p["material"] = len(mats)
                mats.append({})
            mats[slot] = export_material(key, tex)
    assert replaced == LOOKS.keys() | PLAIN
    root = next(n for n in data["nodes"] if n["name"] == "CSAW")
    root["extras"]["purpose"] = bpy.data.objects["CSAW"]["purpose"]
    data["asset"]["generator"] += " + CSAW switches21"
    save_glb(out / f"CSAW_21{suffix}.glb", data, blocks)


def save_project(out):
    bpy.context.scene.name = "CSAW   /   21"
    bpy.data.objects["CSAW"]["purpose"] = "CSAW 21 · selector and bolt catch · exterior game art"
    note = bpy.data.texts["00 • 开始审阅"]
    previous = note.as_string()
    note.clear()
    note.write("CSAW　/　21　快慢机与挂机释放片　·　待评审\n"
               "第 1 帧看 22 组快慢机两侧的浅色短线和竖纹，第 235、315 帧查看转动后的反光。\n"
               "第 443、452 帧看 12 组挂机释放片的外沿、横纹和下方的圆饰。\n"
               "离线对照页在项目的 viewer/switches.html。\n\n" + previous)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                view = area.spaces.active.region_3d
                view.view_location = Vector((0.697, -0.187, -0.275))
                view.view_rotation = Vector((0.23, -1, 0.21)).to_track_quat("-Z", "Y")
                view.view_distance = 1.24
                view.view_perspective = "ORTHO"
    bpy.context.view_layer.objects.active = bpy.data.objects["Selector • pointer.001"]
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "CSAW_21.blend"), compress=True, relative_remap=False)


def main():
    if not bpy.app.background:
        raise RuntimeError("Use background Blender to avoid replacing the open document.")
    renders = ROOT / "renders"
    renders.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="switches21-", dir=renders))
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
