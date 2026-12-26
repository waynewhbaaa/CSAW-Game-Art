"""Build the V16 exterior finish in a fresh directory. Use Blender -b -t 1 for byte-stable tangents."""
import sys
import tempfile
from pathlib import Path

import bpy
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from artwork import (batch, embed_maps, evaluated_corners, load_glb, paint_mesh, replace_streams,
                     save_glb, surface_material)
from finish16 import GUARD, MAPS, SHROUD, export_uv, make_maps, project

MODELS = ROOT / "models"
MODULES = ("02_Upper receiver", "03_Lower receiver", GUARD)
OLD = ("01 • Graphite / receiver", "02 • Smoked aluminium")
NEW = ("16 • Black / satin graphite", "16 • Black / cool trim")
UV = "16 • Black metal"
SHEEN = 0.91


def objects():
    return sorted((o for o in bpy.context.scene.objects if o.type == "MESH" and o.parent
                   and o.parent.name in MODULES and len(o.material_slots) == 1
                   and o.data.materials[0].name in OLD + NEW), key=lambda ob: ob.name)


def refine(ob):
    """Keep the source mesh editable. Only remove the collapsed edge pass on the perforated shell."""
    if not ob.modifiers:
        return
    bevel = ob.modifiers[0]
    assert bevel.type == "BEVEL"
    if ob.name == SHROUD:
        ob.modifiers.remove(bevel)
        # The default viewport tessellation creates slivers on several concave caps.
        tri = ob.modifiers.new("16 • Clean shading triangles", "TRIANGULATE")
        tri.quad_method = tri.ngon_method = "BEAUTY"
        tri.keep_custom_normals = True
        return
    bevel.loop_slide = False
    # Merge redundant knots before the bevel. Wider silhouettes need more cleanup
    # than the narrow trim. Do not weld separate ribs or change the base mesh.
    name = ob.name.removesuffix(".001")
    if name in {"Lower • forging", "Catch • fence", "Raised shoulder"}:
        # Even segments avoid coincident UVs at multi-way bevel junctions.
        bevel.segments = 4
    distance = {"Raised shoulder": 0.0025, "Lower • forging": 0.0025,
                "Catch • fence": 0.002, "06A • 04  Lower light break": 0.0003}.get(name, 0.001)
    if name not in {"Rail bed", "Front • lower flange", "Reinforcement • fillet",
                    "Selector • flange", "Release • grooves"}:
        weld = ob.modifiers.new("16 • Merge tiny corners", "WELD")
        weld.merge_threshold = distance
        ob.modifiers.move(len(ob.modifiers) - 1, 0)
    planar = ob.modifiers.new("16 • Planar cleanup", "DECIMATE")
    planar.decimate_type = "DISSOLVE"
    planar.angle_limit = 0.003
    planar.delimit = {"NORMAL"}
    ob.modifiers.move(len(ob.modifiers) - 1, 1 if ob.modifiers[0].type == "WELD" else 0)


def prepare():
    bpy.ops.wm.open_mainfile(filepath=str(MODELS / "CSAW_15.blend"), use_scripts=False)
    bpy.context.scene.frame_set(1)
    bpy.context.view_layer.update()
    targets = objects()
    assert len(targets) == 48
    for ob in targets:
        refine(ob)
        paint_mesh(ob, UV, project)
    bpy.context.view_layer.update()
    return targets


def materials(folder, targets):
    body = surface_material(folder, NEW[0], MAPS, "16", (0.05, 0.054, 0.063, 1), True)
    trim = body.copy()
    trim.name = NEW[1]
    tree = trim.node_tree
    rough = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED").inputs["Roughness"]
    multiply = tree.nodes.new("ShaderNodeMath")
    multiply.operation = "MULTIPLY"
    multiply.inputs[1].default_value = SHEEN
    multiply.location = (-180, 20)
    tree.links.new(rough.links[0].from_socket, multiply.inputs[0])
    tree.links.new(multiply.outputs[0], rough)
    for ob in targets:
        ob.data.materials[0] = (body, trim)[OLD.index(ob.data.materials[0].name)]


def save_project(out):
    bpy.context.scene.name = "CSAW   /   16"
    bpy.data.objects["CSAW"]["purpose"] = "CSAW 16 · satin graphite · exterior game art"
    note = bpy.data.texts["00 • 开始审阅"]
    previous = note.as_string()
    note.clear()
    note.write("CSAW　/　16　黑色机匣与护木　·　待评审\n"
               "第 1 帧用材质预览检查 02、03、06 组。观察斜光下的长边、孔沿和相邻宽面。\n"
               "基础网格保留，调整过的倒角和清理步骤在修改器面板中。\n"
               "离线对照页在项目的 viewer/metal.html。\n\n" + previous)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                view = area.spaces.active.region_3d
                view.view_location = Vector((-0.41, 0, -0.11))
                view.view_rotation = Vector((0.43, -1, -0.31)).to_track_quat("-Z", "Y")
                view.view_distance = 3.72
                view.view_perspective = "ORTHO"
    bpy.context.view_layer.objects.active = bpy.data.objects["Upper • main forging"]
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "CSAW_16.blend"), compress=True, relative_remap=False)


def lite_segments(targets):
    """Use fewer arcs on narrow trim, retaining two steps on large silhouette turns."""
    broad = {"Lower • forging", "Guard • lower arc", "Raised shoulder", "Magazine well • flared",
             "Magazine well • rim", "Catch • fence", "Upper • spine"}
    for ob in targets:
        for mod in ob.modifiers:
            if mod.type == "BEVEL":
                mod.segments = 2 if ob.name.removesuffix(".001") in broad else 1
    bpy.context.view_layer.update()


def corners(ob, pivot, depsgraph):
    return evaluated_corners(ob, pivot, depsgraph, UV, export_uv)


def build_glb(out, suffix, targets):
    """Replace just the six black-metal batches. Preserve the other meshes, animations and artwork."""
    data, blocks = load_glb(MODELS / f"CSAW_15{suffix}.glb")
    depsgraph = bpy.context.evaluated_depsgraph_get()
    tex = embed_maps(data, blocks, out / "surface", MAPS)
    mats = data["materials"]
    # Only the former graphite slot is exclusive. Preserve the old aluminium
    # slot for the components outside the three edited modules.
    index = next(i for i, mat in enumerate(mats) if mat["name"] == OLD[0])
    assert all(m["name"] in MODULES for m in data["meshes"] for p in m["primitives"] if p["material"] == index)
    trim = len(mats)
    count = 0
    for mesh in data["meshes"]:
        if mesh["name"] not in MODULES:
            continue
        pivot = next(n["translation"] for n in data["nodes"] if n["name"] == mesh["name"])
        for primitive in mesh["primitives"]:
            old = mats[primitive["material"]]["name"]
            if old not in OLD:
                continue
            count += 1
            slot = OLD.index(old)
            parts = [o for o in targets if o.parent.name == mesh["name"] and o.data.materials[0].name == NEW[slot]]
            replace_streams(data, blocks, primitive, batch(parts, pivot, depsgraph, corners))
            primitive["material"] = (index, trim)[slot]
    assert count == 6
    mats.append({})
    for i, name, rough in [(index, NEW[0], 1), (trim, NEW[1], SHEEN)]:
        mats[i] = {"name": name, "doubleSided": True, "normalTexture": {"index": tex + 2},
                   "pbrMetallicRoughness": {"baseColorTexture": {"index": tex}, "roughnessFactor": rough,
                                            "metallicRoughnessTexture": {"index": tex + 1}}}
    root = next(n for n in data["nodes"] if n["name"] == "CSAW")
    root["extras"]["purpose"] = bpy.data.objects["CSAW"]["purpose"]
    data["asset"]["generator"] += " + CSAW metal16"
    save_glb(out / f"CSAW_16{suffix}.glb", data, blocks)


def main():
    if not bpy.app.background:
        raise RuntimeError("Use background Blender to avoid replacing the open document.")
    renders = ROOT / "renders"
    renders.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="metal16-", dir=renders))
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
