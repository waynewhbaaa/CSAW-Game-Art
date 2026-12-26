"""Rebuild the V26 ensemble pass from the V25 working files."""
import sys
import tempfile
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from artwork import (batch, embed_maps, load_glb, mesh_corners, replace_streams, save_glb,
                     surface_material)
from bevel26 import bevel_fix, legacy_parts, legacy_streams, lettering, process, retain_edges, simplify
from contact26 import bake, export_colors
from palette26 import repaint, trim_factors, trims, update_images
from finish26 import MAPS, UV, export_uv, make_maps, paint, part

MODELS = ROOT / "models"
BASE = MODELS / "CSAW_25.blend"
EXTRA = (8, 14, 18, 21)
FRAMES = {18: 49, 21: 255}
# Short edges along the legacy profiles would otherwise fold back on themselves.
WELDS = {"reverse face": 0.00191, "scalloped silhouette": 0.0003,
         "thin top wing": 0.00196, "swept bridge": 0.00117,
         "scalloped shell": 0.00065}


def refine(ob):
    mods = ob.modifiers
    clean = mods.new("26 • Clean planar faces", "DECIMATE")
    clean.decimate_type = "DISSOLVE"
    clean.angle_limit = 0.015
    clean.delimit = {"NORMAL", "UV"}
    mods.move(len(mods) - 1, 0)
    if len(mods) > 1:
        bevel, normals = mods[1:]
        bevel.angle_limit = 0.72
        bevel.harden_normals = True
        bevel.loop_slide = False
        normals.keep_sharp = True
    if part(ob) in WELDS:
        weld = mods.new("26 • Short edges", "WELD")
        weld.merge_threshold = WELDS[part(ob)]
        mods.move(len(mods) - 1, 0)
    tri = mods.new("26 • Triangle order", "TRIANGULATE")
    tri.ngon_method = tri.quad_method = "BEAUTY"
    tri.keep_custom_normals = True
    key = part(ob)
    if key == "central highlight":
        bevel.width = 0.00049
    if key in {"central highlight", "scalloped shell", "thin top wing", "swept bridge"}:
        # Follow the exterior crests only. Continuing the radius down both sides
        # of a narrow recess collapses the UVs at the inside corners.
        mesh = ob.data
        bm = bmesh.new()
        try:
            bm.from_mesh(mesh)
            if key == "swept bridge":
                x = np.array([(ob.matrix_local @ v.co).x for v in mesh.vertices])
                ends = np.array([e.vertices[:] for e in mesh.edges])
                sides = (np.abs(x[ends] - x.min()) < 0.00025).all(axis=1)
                sides |= (np.abs(x[ends] - x.max()) < 0.00025).all(axis=1)
                mask = sides & np.array([e.calc_face_angle() > 0.72 for e in bm.edges])
            else:
                mask = np.array([e.calc_face_angle_signed() > 0.72 for e in bm.edges])
        finally:
            bm.free()
        attr = mesh.attributes.new("bevel_weight_edge", "FLOAT", "EDGE")
        attr.data.foreach_set("value", mask.astype(np.float32))
        bevel.limit_method = "WEIGHT"
    elif key == "reverse face":
        bevel.angle_limit = 1.04
    paint(ob)


def reduce(ob):
    large = {"scalloped shell", "thin top wing", "swept bridge", "scalloped silhouette",
             "reverse face", "rolled terminal"}
    for md in ob.modifiers:
        if md.type == "BEVEL":
            md.segments = 2 if part(ob) in large else 1


def corners(ob, pivot, dg):
    return mesh_corners(ob, ob.evaluated_get(dg).data, ob.matrix_local, pivot, UV, export_uv)


# Keys identify the source group and the V25 material number within that group.
LOOKS = {
    (8, 2): ("Tip / shell", 0.87, 1, 0.94),
    (8, 3): ("Tip / shadow rings", 0.43, 1, 0.74),
    (8, 4): ("Tip / rim and stem", 1, 0.89, 1),
    (8, 5): ("Tip / inset", 0.49, 1, 0.5),
    (8, 22): ("Tip / collar", 0.69, 0.86, 1),
    (14, 3): ("Hinge / enamel", 0.42, 1, 0.67),
    (14, 5): ("Hinge / inner rim", 0.25, 1, 0.57),
    (14, 22): ("Hinge / black spindle", 0.61, 0.91, 1),
    (14, 42): ("Hinge / graphite", 0.96, 0.96, 1),
    (14, 43): ("Hinge / frosted shoulder", 0.77, 1, 0.91),
    (14, 44): ("Hinge / soft wells", 0.32, 1, 0.39),
    (14, 45): ("Hinge / medallion", 0.93, 0.84, 1),
    (18, 29): ("Status / red glass", 1, 1, 1),
    (21, 14): ("Prop / worn brass", 1, 1, 1),
    (21, 22): ("Prop / dark end", 0.064, 1, 0.83),
}
EMISSION = 3.2


def label(key):
    return "26 • " + LOOKS[key][0]


def groups():
    return {int(g.name[:2]): g for g in bpy.data.objects["CSAW"].children if g.name[:2].isdigit()}


def extra_parts():
    by_name = {label(key): key for key in LOOKS}
    result = {key: [] for key in LOOKS}
    for i, group in groups().items():
        if i not in EXTRA:
            continue
        for ob in sorted(group.children, key=lambda o: o.name):
            mat, = ob.data.materials
            key = by_name.get(mat.name, (i, int(mat.name[:2])))
            result[key].append(ob)
    assert all(result.values()) and sum(map(len, result.values())) == 44
    return result


def prepare(parts, transform):
    for i in EXTRA:
        bpy.context.scene.frame_set(FRAMES.get(i, 1))
        for key, pieces in parts.items():
            if key[0] == i:
                for ob in pieces:
                    transform(ob)
    bpy.context.scene.frame_set(1)


def materials(folder, parts):
    master = surface_material(folder, "26 / Small parts", MAPS, "26", (0.04, 0.045, 0.05, 1), True)
    for key, (_, tint, rough, metal) in LOOKS.items():
        mat = master.copy()
        mat.name = label(key)
        tree = mat.node_tree
        shader = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
        rgb = {(18, 29): (1, 0.04, 0.008), (21, 14): (0.48, 0.28, 0.082),
               (21, 22): (0.032, 0.02, 0.01)}.get(key, tuple(tint * c for c in (0.044, 0.048, 0.053)))
        mat.diffuse_color = (*rgb, 1)
        if key[0] == 18:
            tree.links.new(shader.inputs["Base Color"].links[0].from_socket, shader.inputs["Emission Color"])
            shader.inputs["Emission Strength"].default_value = EMISSION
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
        for ob in parts[key]:
            ob.data.materials[0] = mat
    bpy.data.materials.remove(master)


def export_material(key, tex):
    _, tint, rough, metal = LOOKS[key]
    pbr = {"baseColorTexture": {"index": tex}, "baseColorFactor": [tint, tint, tint, 1],
           "metallicFactor": metal, "roughnessFactor": rough, "metallicRoughnessTexture": {"index": tex + 1}}
    mat = {"name": label(key), "doubleSided": True, "pbrMetallicRoughness": pbr,
           "normalTexture": {"index": tex + 2}}
    if key[0] == 18:
        mat.update(emissiveTexture={"index": tex}, emissiveFactor=[1, 1, 1],
                   extensions={"KHR_materials_emissive_strength": {"emissiveStrength": EMISSION}})
    return mat


def detail_streams(data, blocks, out, parts):
    dg = bpy.context.evaluated_depsgraph_get()
    tex = embed_maps(data, blocks, out / "surface", MAPS)
    mats = data["materials"]
    used = {p["material"] for m in data["meshes"] if int(m["name"][:2]) not in EXTRA for p in m["primitives"]}
    seen = set()
    for mesh in data["meshes"]:
        i = int(mesh["name"][:2])
        if i not in EXTRA:
            continue
        bpy.context.scene.frame_set(FRAMES.get(i, 1))
        for p in mesh["primitives"]:
            slot = p["material"]
            key = (i, int(mats[slot]["name"][:2]))
            assert key not in seen and "targets" not in p
            seen.add(key)
            replace_streams(data, blocks, p, batch(parts[key], (0, 0, 0), dg, corners))
            material = export_material(key, tex)
            if slot in used:
                p["material"] = len(mats)
                mats.append(material)
            else:
                mats[slot] = material
    assert seen == LOOKS.keys()
    bpy.context.scene.frame_set(1)


def build_glb(out, suffix, parts, legacy, labels):
    data, blocks = load_glb(MODELS / f"CSAW_25{suffix}.glb")
    detail_streams(data, blocks, out, parts)
    legacy_streams(data, blocks, legacy, labels)
    trim_factors(data)
    update_images(data, blocks, out / "surface" / "26")
    export_colors(data, blocks, groups(), FRAMES)
    root = next(n for n in data["nodes"] if n["name"] == "CSAW")
    root["extras"]["purpose"] = bpy.data.objects["CSAW"]["purpose"]
    data["asset"]["generator"] += " + CSAW ensemble26"
    save_glb(out / f"CSAW_26{suffix}.glb", data, blocks)


def save_project(out):
    bpy.context.scene.name = "CSAW   /   26"
    bpy.data.objects["CSAW"]["purpose"] = "CSAW 26 · 22 modules · exterior game art"
    note = bpy.data.texts["00 • 开始审阅"]
    previous = note.as_string()
    note.clear()
    note.write("CSAW　/　26　整模精修　·　待评审\n"
               "第 1 帧看整模，第 49 帧看灯面，第 125 帧看折叠座，第 258 帧看弹壳道具。\n"
               "在大纲中展开 01 至 22 组。08 组被 09 组遮住，可在局部视图中单独查看。\n"
               "26 • Contact 控制同组零件之间的明暗。灯面、玻璃与文字保留独立的颜色。\n"
               "离线对照页在项目的 viewer/ensemble.html。\n\n" + previous)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                view = area.spaces.active.region_3d
                view.view_location = Vector((-0.16, 0, -0.415))
                view.view_rotation = Vector((0.33, 1, 0.24)).to_track_quat("-Z", "Y")
                view.view_distance = 5.75
                view.view_perspective = "ORTHO"
    bpy.context.view_layer.objects.active = bpy.data.objects["CSAW"]
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "CSAW_26.blend"), compress=True, relative_remap=False)


def main():
    if not bpy.app.background:
        raise RuntimeError("Use background Blender to avoid replacing the open document.")
    renders = ROOT / "renders"
    renders.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="ensemble26-", dir=renders))
    folder = out / "surface"
    folder.mkdir()
    bpy.ops.wm.open_mainfile(filepath=str(BASE), use_scripts=False)
    bpy.context.scene.frame_set(1)
    parts = extra_parts()
    legacy = legacy_parts(groups())
    prepare(parts, refine)
    process(legacy, bevel_fix)
    labels = lettering(groups()[5])
    make_maps(folder)
    materials(folder, parts)
    trims()
    repaint(MODELS / "surface", folder / "26")
    bake(groups(), FRAMES)
    save_project(out)
    build_glb(out, "", parts, legacy, labels)
    prepare(parts, reduce)
    process(legacy, simplify)
    legacy.update(retain_edges(groups()))
    build_glb(out, "_Lite", parts, legacy, labels)
    print("Rebuilt artwork", out)


if __name__ == "__main__":
    main()
