"""Rebuild the V19 exterior game artwork and both GLBs from V18 in background Blender."""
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
from finish19 import (GRIP, LEAD, MAPS, PAD, SIZE, WIRE, WIRE_TILE, export_uv, make_maps, piece,
                      project, wire_uv)

MODELS = ROOT / "models"
UV = "19 • Grip and remote"
# Original material slot -> (new material, linear tint, roughness, metallic multiplier)
LOOKS = {
    (GRIP, "26 • Pebbled nylon"): ("19 • AFG / pebbled frame", 1, 1, 0),
    (GRIP, "06 • Stock / polymer"): ("19 • AFG / molded trim", 0.80, 0.95, 0),
    (GRIP, "27 • Graphite anti-slip"): ("19 • AFG / inset", 0.56, 1, 0),
    (GRIP, "08 • Stippled grip"): ("19 • AFG / traction ribs", 0.91, 0.94, 0),
    (GRIP, "25 • Forging / bead blast"): ("19 • AFG / fine strakes", 0.64, 0.84, 0),
    (LEAD, "28 • Rubberised trim"): ("19 • Lead / smooth jacket", 0.82, 1, 0),
    (LEAD, "07 • Elastomer"): ("19 • Lead / rubber boots", 0.65, 1, 0),
    (LEAD, "06 • Stock / polymer"): ("19 • Remote / formed rim", 0.93, 0.92, 0.08),
    (LEAD, "03 • Carbon black"): ("19 • Remote / dark case", 0.58, 0.98, 0.18),
    (LEAD, "25 • Forging / bead blast"): ("19 • Remote / satin trim", 0.98, 0.78, 0.78),
    (PAD, "27 • Graphite anti-slip"): ("19 • Pad / soft field", 0.84, 1, 0),
    (PAD, "08 • Stippled grip"): ("19 • Pad / raised rubber", 1, 0.94, 0),
}
INK = (GRIP, "04 • Parkerized steel")
PLAIN = {
    INK, (GRIP, "03 • Carbon black"), (GRIP, "02 • Smoked aluminium"),
    (LEAD, "02 • Smoked aluminium"), (LEAD, "04 • Parkerized steel"),
    *((group, name) for group in (GRIP, LEAD) for name in ("05 • Recess", "22 • Bolt black")),
}
LABEL = "19 • AFG / printed grey"
PRINT_COLOR = (0.089, 0.096, 0.10, 1)
CABLE = "19 • Lead / continuous UV"


def objects():
    reverse = {(key[0], slot[0]): key for key, slot in LOOKS.items()}
    reverse[GRIP, LABEL] = INK
    reverse[LEAD, CABLE] = LEAD, "28 • Rubberised trim"
    result = {}
    for ob in sorted(bpy.context.scene.objects, key=lambda o: o.name):
        if not ob.parent or ob.parent.name not in (GRIP, LEAD, PAD):
            continue
        assert len(ob.material_slots) == 1
        key = ob.parent.name, ob.data.materials[0].name
        result[ob] = reverse.get(key, key)
    assert set(result.values()) == LOOKS.keys() | PLAIN
    return result


def refine(ob):
    """Keep source vertices and rebuild the visible edge highlights non-destructively."""
    k = piece(ob)
    if k == "side flutes":
        # Seat all eight little strokes on the raised diagonal field.
        ob.delta_location = (0.05, 0, -0.082)
    mods = ob.modifiers
    if mods:
        assert [m.type for m in mods] == ["BEVEL", "WEIGHTED_NORMAL"]
        bevel = mods[0]
        bevel.loop_slide = False
        bevel.segments = 3 if k in {"continuous open brace", "center pad", "collar"} else 2
        bevel.width *= {"lower shoulder": 0.72, "heel seam": 0.55, "pommel": 0.55,
                        "Socket head": 0.80}.get(k, 1)
    weld = mods.new("19 • Close tiny corners", "WELD")
    weld.merge_threshold = 0.00004
    mods.move(len(mods) - 1, 0)
    clean = mods.new("19 • Clean planar edges", "DECIMATE")
    clean.decimate_type = "DISSOLVE"
    clean.angle_limit = 0.01
    clean.delimit = {"NORMAL"}
    mods.move(len(mods) - 1, 1)
    tri = mods.new("19 • Final triangles", "TRIANGULATE")
    tri.quad_method = tri.ngon_method = "BEAUTY"
    tri.keep_custom_normals = True


def prepare():
    bpy.ops.wm.open_mainfile(filepath=str(MODELS / "CSAW_18.blend"), use_scripts=False)
    bpy.context.scene.frame_set(1)
    targets = objects()
    for ob, key in targets.items():
        if ob.type == "MESH":
            refine(ob)
        if key == INK:
            ob.delta_location.y = -0.00105 * np.sign(ob.matrix_world.translation.y)
    bpy.context.view_layer.update()
    for ob, key in targets.items():
        if key in LOOKS and ob.type == "MESH":
            paint_mesh(ob, UV, project)
    bpy.context.view_layer.update()
    return targets


def lite_segments(targets):
    """Simplify the smaller edges, retaining the outline of the opening and the moving button."""
    for ob in targets:
        if ob.name == WIRE:
            # Preserve the circular cross-section. Only simplify the curve longitudinally.
            ob.data.resolution_u = 5
        if ob.type != "MESH":
            continue
        k = piece(ob)
        for mod in list(ob.modifiers):
            if mod.type == "BEVEL":
                if k in {"continuous open brace", "center pad", "ribbed rubber", "collar", "base",
                         "retaining strap", "toe pad", "pommel", "index stop"}:
                    mod.segments = 1
                    if k == "center pad":
                        mod.width *= 0.55
                elif k != "lower shoulder":
                    ob.modifiers.remove(mod)
            elif mod.type == "DECIMATE":
                mod.delimit = {"NORMAL", "UV"}
                if k == "continuous open brace":
                    mod.angle_limit = 0.14
                elif k == "front land":
                    mod.angle_limit = 0.54
                elif k in {"toe pad", "plug", "plug ring", "strain relief", "light socket", "dark lens", "pad ferrule"}:
                    mod.angle_limit = 0.18
                elif k in {"traction land", "side flutes", "Recess", "mount shadow"}:
                    mod.angle_limit = 0.41
                else:
                    mod.angle_limit = 0.28 if k == "ribbed rubber" else 0.34
    bpy.context.view_layer.update()


def corners(ob, pivot, dg):
    if ob.name == WIRE:
        return evaluated_corners(ob, pivot, dg, "UVMap", wire_uv)
    return evaluated_corners(ob, pivot, dg, UV, export_uv)


def plain_corners(ob, pivot, dg):
    return evaluated_corners(ob, pivot, dg)


def materials(folder, targets):
    master = surface_material(folder, LOOKS[GRIP, "26 • Pebbled nylon"][0], MAPS, "19",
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
    # Blender generates curve UVs at evaluation time. Map that same strip into the atlas in nodes.
    cable = variants[LEAD, "28 • Rubberised trim"].copy()
    cable.name = CABLE
    tree = cable.node_tree
    coords = next(n for n in tree.nodes if n.type == "TEX_COORD")
    coords.location.x -= 260
    mapping = tree.nodes.new("ShaderNodeVectorMath")
    mapping.operation = "MULTIPLY_ADD"
    mapping.location = (-1030, 120)
    x, y, w, h = WIRE_TILE
    mapping.inputs[1].default_value = (w / SIZE, h / SIZE, 1)
    mapping.inputs[2].default_value = (x / SIZE, 1 - (y + h) / SIZE, 0)
    tree.links.new(coords.outputs["UV"], mapping.inputs[0])
    for image in (n for n in tree.nodes if n.type == "TEX_IMAGE"):
        tree.links.new(mapping.outputs[0], image.inputs["Vector"])
    ink = variants[INK] = bpy.data.materials.new(LABEL)
    shader = next(n for n in ink.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    ink.diffuse_color = shader.inputs["Base Color"].default_value = PRINT_COLOR
    ink.roughness = shader.inputs["Roughness"].default_value = 0.61
    for ob, key in targets.items():
        if key in variants:
            ob.data.materials[0] = cable if ob.name == WIRE else variants[key]


def export_material(key, tex):
    if key == INK:
        pbr = {"baseColorFactor": list(PRINT_COLOR), "metallicFactor": 0, "roughnessFactor": 0.61}
        return {"name": LABEL, "doubleSided": True, "pbrMetallicRoughness": pbr}
    name, tint, rough, metal = LOOKS[key]
    pbr = {"baseColorTexture": {"index": tex}, "baseColorFactor": [tint, tint, tint, 1],
           "metallicFactor": metal, "roughnessFactor": rough, "metallicRoughnessTexture": {"index": tex + 1}}
    return {"name": name, "doubleSided": True, "pbrMetallicRoughness": pbr, "normalTexture": {"index": tex + 2}}


def build_glb(out, suffix, targets):
    data, blocks = load_glb(MODELS / f"CSAW_18{suffix}.glb")
    dg = bpy.context.evaluated_depsgraph_get()
    tex = embed_maps(data, blocks, out / "surface", MAPS)
    mats = data["materials"]
    replaced = set()
    for mesh in data["meshes"]:
        group = mesh["name"]
        if group not in {GRIP, LEAD, PAD}:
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
    data["asset"]["generator"] += " + CSAW front19"
    save_glb(out / f"CSAW_19{suffix}.glb", data, blocks)


def save_project(out):
    bpy.context.scene.name = "CSAW   /   19"
    bpy.data.objects["CSAW"]["purpose"] = "CSAW 19 · foregrip and remote · exterior game art"
    note = bpy.data.texts["00 • 开始审阅"]
    previous = note.as_string()
    note.clear()
    note.write("CSAW　/　19　三角前握把与鼠尾开关　·　待评审\n"
               "第 1 帧在材质预览下看 15 组的内缘与底部横纹。斜面上的短纹已收进面板内。\n"
               "16 组鼠尾线保留为可编辑的贝塞尔曲线。第 49 帧看 17 组压板和原指示灯。\n"
               "离线对照页在项目的 viewer/front.html。\n\n" + previous)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                view = area.spaces.active.region_3d
                view.view_location = Vector((-1.45, 0, -0.08))
                view.view_rotation = Vector((-0.21, 1, -0.21)).to_track_quat("-Z", "Y")
                view.view_distance = 2.54
                view.view_perspective = "ORTHO"
    bpy.context.view_layer.objects.active = bpy.data.objects["AFG • continuous open brace"]
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "CSAW_19.blend"), compress=True, relative_remap=False)


def main():
    if not bpy.app.background:
        raise RuntimeError("Use background Blender to avoid replacing the open document.")
    renders = ROOT / "renders"
    renders.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="front19-", dir=renders))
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
