"""Prepare the V17 game-art project and both glTF variants from V16. Run Blender in background with -t 1."""
import sys
import tempfile
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from artwork import (batch, embed_maps, evaluated_corners, load_glb, paint_mesh, replace_streams,
                     save_glb, surface_material)
from finish17 import MAG, MAPS, SHELL, STOCK, export_uv, make_maps, project

MODELS = ROOT / "models"
UV = "17 • Stock and magazine"
# (Module, former material) -> (new name, linear color multiplier, roughness multiplier).
# The three shared V16 metal slots must remain available to the rest of the scene.
LOOKS = {
    (MAG, "12 • Magazine / oxide"): ("17 • Magazine / pressed oxide", 1, 1),
    (MAG, "04 • Parkerized steel"): ("17 • Magazine / satin seams", 0.94, 0.88),
    (MAG, "03 • Carbon black"): ("17 • Magazine / dark base", 1, 1),
    (MAG, "02 • Smoked aluminium"): ("17 • Magazine / rolled lip", 0.97, 0.86),
    (STOCK, "38 • CTR / molded shell"): ("17 • CTR / molded shell", 1, 0.91),
    (STOCK, "39 • CTR / molded web"): ("17 • CTR / textured web", 0.82, 0.96),
    (STOCK, "40 • CTR / no-slip heel"): ("17 • CTR / rubber heel", 1, 0.91),
    (STOCK, "41 • CTR / recessed field"): ("17 • CTR / inset rubber", 0.62, 0.99),
}


def module(ob):
    while ob:
        if ob.name in (MAG, STOCK):
            return ob.name
        ob = ob.parent
    return None


def objects():
    new = {(group, name) for (group, _), (name, _, _) in LOOKS.items()}
    keys = new | LOOKS.keys()
    return sorted((o for o in bpy.context.scene.objects if o.type == "MESH" and len(o.material_slots) == 1
                   and (module(o), o.data.materials[0].name) in keys), key=lambda ob: ob.name)


def refine(ob):
    """Keep each source mesh. Remove the old collapsed bevel on tightly tessellated contours."""
    mods = ob.modifiers
    assert [m.type for m in mods] == ["BEVEL", "WEIGHTED_NORMAL"]
    key = ob.name.removeprefix("CTR • ").removesuffix(".001")
    if key in {"continuous cheek", "open triangle", "contoured spine", "rubber shoulder pad",
               "molded trisect", "recessed heel pattern"}:
        mods.remove(mods[0])
    else:
        mods[0].loop_slide = False
    distance = {SHELL: 0.003, "open triangle": 0.0001, "contoured spine": 0.002,
                "continuous cheek": 0.0005, "rubber shoulder pad": 0.0002, "molded trisect": 0}.get(key, 0.001)
    if distance:
        weld = mods.new("17 • Merge tiny corners", "WELD")
        weld.merge_threshold = distance
        mods.move(len(mods) - 1, 0)
    clean = mods.new("17 • Planar cleanup", "DECIMATE")
    clean.decimate_type = "DISSOLVE"
    clean.angle_limit = 0.003
    # A few short planar runs straddle the seam of the cylindrical crown chart.
    clean.delimit = {"NORMAL", "UV"} if key == "continuous cheek" else {"NORMAL"}
    mods.move(len(mods) - 1, int(bool(distance)))
    tri = mods.new("17 • Clean cap triangles", "TRIANGULATE")
    tri.quad_method = tri.ngon_method = "BEAUTY"
    tri.keep_custom_normals = True


def prepare():
    bpy.ops.wm.open_mainfile(filepath=str(MODELS / "CSAW_16.blend"), use_scripts=False)
    bpy.context.scene.frame_set(1)
    bpy.context.view_layer.update()
    targets = objects()
    assert len(targets) == 32
    for ob in targets:
        refine(ob)
        paint_mesh(ob, UV, project)
    bpy.context.view_layer.update()
    return targets


def materials(folder, targets):
    master = surface_material(folder, LOOKS[MAG, "12 • Magazine / oxide"][0], MAPS, "17",
                              (0.067, 0.076, 0.085, 1), True)
    variants = {}
    for key, (name, tint, rough) in LOOKS.items():
        mat = master if name == master.name else master.copy()
        variants[key] = mat
        mat.name = name
        if key[0] == STOCK:
            mat.diffuse_color = (0.019 * tint, 0.021 * tint, 0.024 * tint, 1)
        tree = mat.node_tree
        shader = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
        for socket, factor in [("Base Color", tint), ("Roughness", rough)]:
            if factor == 1:
                continue
            color = socket == "Base Color"
            node = tree.nodes.new("ShaderNodeVectorMath" if color else "ShaderNodeMath")
            node.operation = "SCALE" if color else "MULTIPLY"
            node.inputs["Scale" if color else 1].default_value = factor
            node.location = (-185, 495 if color else 60)
            dest = shader.inputs[socket]
            tree.links.new(dest.links[0].from_socket, node.inputs[0])
            tree.links.new(node.outputs[0], dest)
    for ob in targets:
        ob.data.materials[0] = variants[module(ob), ob.data.materials[0].name]


def save_project(out):
    bpy.context.scene.name = "CSAW   /   17"
    bpy.data.objects["CSAW"]["purpose"] = "CSAW 17 · stock and magazine · exterior game art"
    note = bpy.data.texts["00 • 开始审阅"]
    previous = note.as_string()
    note.clear()
    note.write("CSAW　/　17　枪托与弹匣　·　待评审\n"
               "第 1 帧用材质预览检查 07 和 04 组。观察贴腮面、三角框与尾垫的光泽差异。\n"
               "第 122 帧看枪托转面，第 396 帧看弹匣纵槽和底边。保留底模和可编辑的清理步骤。\n"
               "离线对照页在项目的 viewer/stock.html。\n\n" + previous)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                view = area.spaces.active.region_3d
                view.view_location = Vector((1.73, 0, -0.80))
                view.view_rotation = Vector((-0.40, -1, -0.27)).to_track_quat("-Z", "Y")
                view.view_distance = 4.05
                view.view_perspective = "ORTHO"
    bpy.context.view_layer.objects.active = bpy.data.objects["CTR • continuous cheek"]
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "CSAW_17.blend"), compress=True, relative_remap=False)


def lite_segments(targets):
    """Reduce the narrow trim first. Preserve the cheek silhouette and the stamped edge highlights."""
    keep = {SHELL, "Floorplate", "Floorplate • lip", "inner lever", "swept latch shroud",
            "Magazine • spine", "Rear seam", "latch bevel"}
    limits = {SHELL: 0.003, "open triangle": 0.003, "molded trisect": 0.003, "continuous cheek": 0.012,
              "rubber shoulder pad": 0.012, "contoured spine": 0.036, "recessed heel pattern": 0.026,
              "lip inside triangle": 0.080, "socket reinforcement": 0.080, "heel medallion": 0.115}
    for ob in targets:
        key = ob.name.removeprefix("CTR • ").removesuffix(".001")
        for mod in list(ob.modifiers):
            if mod.type == "BEVEL":
                if key in keep:
                    mod.segments = 1
                else:
                    ob.modifiers.remove(mod)
            elif mod.type == "DECIMATE":
                mod.angle_limit = limits.get(key, 0.022)
                if key in {"socket reinforcement", "lip inside triangle", "heel medallion"}:
                    mod.delimit = {"NORMAL", "UV"}
    bpy.context.view_layer.update()


def corners(ob, pivot, depsgraph):
    return evaluated_corners(ob, pivot, depsgraph, UV, export_uv)


def resize_compact(data, blocks, primitive, count):
    """The V16 CTR Compact target has the same translation on every corner of each sleeve part."""
    assert primitive["extras"]["artZone"] == "sleeve"
    target, = primitive["targets"]
    assert target.keys() == {"POSITION"}
    acc = data["accessors"][target["POSITION"]]
    view = acc["bufferView"]
    assert acc["count"] == data["accessors"][primitive["attributes"]["POSITION"]]["count"]
    assert acc["componentType"] == 5126 and acc["type"] == "VEC3" and acc["min"] == acc["max"]
    delta = bytes(blocks[view][:12])
    assert blocks[view] == delta * acc["count"]
    blocks[view] = delta * count
    acc["count"] = count


def label_streams(data):
    """The two small V16 text meshes share one primitive on the stock."""
    stock = next(m for m in data["meshes"] if m["name"] == STOCK)
    mark, = [p for p in stock["primitives"] if data["materials"][p["material"]]["name"] == "25 • Forging / bead blast"]
    return mark, (*mark["attributes"].values(), mark["indices"], mark["targets"][0]["POSITION"])


def restore_label(data, blocks):
    """Retain the intact letter outlines instead of the incomplete Lite strokes."""
    source, original = load_glb(MODELS / "CSAW_16.glb")
    mark, indices = label_streams(data)
    assert (mark, indices) == label_streams(source)
    for i in indices:
        acc = source["accessors"][i]
        key = acc["bufferView"]
        assert key == data["accessors"][i]["bufferView"]
        data["accessors"][i] = acc
        blocks[key] = original[key]


def build_glb(out, suffix, targets):
    data, blocks = load_glb(MODELS / f"CSAW_16{suffix}.glb")
    dg = bpy.context.evaluated_depsgraph_get()
    if suffix:
        restore_label(data, blocks)
    tex = embed_maps(data, blocks, out / "surface", MAPS)
    mats = data["materials"]
    replaced = set()
    for mesh in data["meshes"]:
        group = mesh["name"]
        if group not in (MAG, STOCK):
            continue
        pivot = next(n["translation"] for n in data["nodes"] if n["name"] == group)
        for primitive in mesh["primitives"]:
            slot = primitive["material"]
            key = group, mats[slot]["name"]
            if key not in LOOKS:
                continue
            replaced.add(key)
            name, tint, rough = LOOKS[key]
            parts = [o for o in targets if module(o) == group and o.data.materials[0].name == name]
            arrays = batch(parts, pivot, dg, corners)
            if group == STOCK:
                resize_compact(data, blocks, primitive, len(arrays[0]))
            replace_streams(data, blocks, primitive, arrays)
            if any(m["name"] != group and p["material"] == slot for m in data["meshes"] for p in m["primitives"]):
                slot = primitive["material"] = len(mats)
                mats.append({})
            mats[slot] = {"name": name, "doubleSided": True, "normalTexture": {"index": tex + 2},
                          "pbrMetallicRoughness": {"baseColorTexture": {"index": tex},
                                                   "baseColorFactor": [tint, tint, tint, 1],
                                                   "roughnessFactor": rough,
                                                   "metallicRoughnessTexture": {"index": tex + 1}}}
    assert replaced == LOOKS.keys()
    root = next(n for n in data["nodes"] if n["name"] == "CSAW")
    root["extras"]["purpose"] = bpy.data.objects["CSAW"]["purpose"]
    data["asset"]["generator"] += " + CSAW stock17"
    save_glb(out / f"CSAW_17{suffix}.glb", data, blocks)


def main():
    if not bpy.app.background:
        raise RuntimeError("Use background Blender to avoid replacing the open document.")
    renders = ROOT / "renders"
    renders.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="stock17-", dir=renders))
    folder = out / "surface"
    folder.mkdir()
    targets = prepare()
    make_maps(folder, targets, bpy.context.evaluated_depsgraph_get())
    materials(folder, targets)
    save_project(out)
    build_glb(out, "", targets)
    lite_segments(targets)
    build_glb(out, "_Lite", targets)
    print("Rebuilt artwork", out)


if __name__ == "__main__":
    main()
