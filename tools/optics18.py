"""Build the V18 Blender project and both runtime variants from V17, with -t 1."""
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix, Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from artwork import (batch, embed_maps, evaluated_corners, load_glb, paint_mesh, replace_streams,
                     save_glb, surface_material)
from finish18 import CAN, MAPS, OPTIC, SHELL, export_uv, make_maps, project

MODELS = ROOT / "models"
UV = "18 • Lens and exterior"
# (V17 module, original material) -> (V18 name, linear tint, roughness, metallic).
LOOKS = {
    (OPTIC, "30 • R4 / matte graphite"): ("18 • R4 / graphite", 0.86, 1, 0.83),
    (OPTIC, "31 • R4 / matte shoulder"): ("18 • R4 / charcoal trim", 0.75, 0.96, 0.88),
    (OPTIC, "32 • R4 / soft metal"): ("18 • R4 / milled edge", 1, 0.82, 1),
    (OPTIC, "33 • R4 / rear flint"): ("18 • R4 / dark flint", 0.49, 0.92, 0.92),
    (OPTIC, "34 • R4 / coating"): ("18 • R4 / shade", 0.29, 1, 0.47),
    (OPTIC, "07 • Elastomer"): ("18 • R4 / elastomer", 0.51, 1, 0),
    (OPTIC, "27 • Graphite anti-slip"): ("18 • R4 / raised keys", 0.86, 1, 0.05),
    (OPTIC, "20 • Optical glass"): ("18 • R4 / coated glass", 1, 1, 1),
    (CAN, "21 • Ceramic graphite"): ("18 • RC2 / fine ceramic", 1, 1, 1),
    (CAN, "04 • Parkerized steel"): ("18 • RC2 / satin edge", 1, 0.89, 1),
    (CAN, "03 • Carbon black"): ("18 • RC2 / charcoal face", 0.62, 1, 0.83),
    (CAN, "22 • Bolt black"): ("18 • RC2 / dark seam", 0.44, 0.93, 0.93),
    (CAN, "02 • Smoked aluminium"): ("18 • RC2 / smoked band", 0.69, 0.97, 0.89),
    (CAN, "05 • Recess"): ("18 • RC2 / shadow", 0.23, 1, 1),
}
# Unmapped details keep their own solid inks or polished finishes.
PLAIN = {
    (OPTIC, "19 • Ruby coating"), (OPTIC, "37 • R4 / machined lip"),
    (OPTIC, "13 • Titanium"), (OPTIC, "06 • Stock / polymer"),
    (OPTIC, "04 • Parkerized steel"), (OPTIC, "24 • Laser etch / cool grey"),
    (OPTIC, "15 • Screen ink"), (OPTIC, "35 • R4 / printed ash"), (CAN, "16 • Etch"),
}


# Shared V17 slots are never edited in place.
ETCH = (CAN, "16 • Etch")
GLINT = (OPTIC, "19 • Ruby coating")
INK = (OPTIC, "15 • Screen ink")
DETAILS = {
    ETCH: ("18 • RC2 / etched grey", (0.013, 0.014, 0.016), 0.50, 0.70),
    GLINT: ("18 • R4 / copper edge", (0.165, 0.022, 0.009), 0.19, 0.66),
    INK: ("18 • R4 / warm ink", (0.58, 0.57, 0.50), 0.56, 0.04),
}
ALPHA = 0.285
STUD = {"Socket head.019", "Recess.019", "Seat.019"}


def objects():
    """Record the original assignment before installing the new materials."""
    reverse = {(key[0], name): key for key, (name, *_) in (LOOKS | DETAILS).items()}
    result = {}
    for ob in sorted(bpy.context.scene.objects, key=lambda ob: ob.name):
        if not ob.parent or ob.parent.name not in {OPTIC, CAN} or len(ob.material_slots) != 1:
            continue
        key = (ob.parent.name, ob.data.materials[0].name)
        key = reverse.get(key, key)
        if key in LOOKS or key in PLAIN:
            result[ob] = key
    assert set(result.values()) == LOOKS.keys() | PLAIN
    return result


def piece(ob):
    return ob.name.split(" • ")[-1].split(".")[0]


def refine(ob):
    """Keep the source mesh. Clean short corners before adding a controlled highlight."""
    mods = ob.modifiers
    key = piece(ob)
    if key == "printed alert":
        # Reduce the depth of the seven old graphic solids and place the entire mark on
        # the flat island. Keep the original local transform accessible via Clear Delta.
        x, y, z = ob.matrix_world.translation
        ob.delta_scale = (0.745, 0.018, 0.745)
        ob.delta_location = (-0.255 * (x + 0.0144), 0.20895 + (y - 0.20934) * 0.018 - y,
                             -0.255 * (z - 0.7326))
    if key == "folded reverse":
        # Smooth across the original triangulation but keep the two creases of the facet.
        ob.data.set_sharp_from_angle(angle=0.32)
        for edge in ob.data.edges:
            a, b = (ob.data.vertices[j].co for j in edge.vertices)
            if abs(a.y - b.y) < 1e-5 and a.y > 0:
                edge.use_edge_sharp = True
        mods[-1].keep_sharp = True
    if mods:
        assert [m.type for m in mods] == ["BEVEL", "WEIGHTED_NORMAL"]
        bevel = mods[0]
        if key in {"single piece tube", "printed alert", "direction graphic", "polished step",
                   "top plane", "inner step", "folded reverse", "swept hinge ear", "fine turned seam", "slot shadow"}:
            mods.remove(bevel)
        else:
            bevel.loop_slide = False
            bevel.segments = 1 if key in {"sculpted dial guard", "split hex"} else 2
            if key in {"hinge tongue", "serial field", "reverse dull face", "flared lip", "direction shield",
                       "underside shadow line"}:
                bevel.width *= 0.55
            if key == "underside shadow":
                bevel.width *= 0.32
            if key == "crescent ear":
                bevel.width *= 0.11
    distance = {"single piece tube": 0.0009, "scalloped saddle": 0.0018, "scalloped bezel": 0.00024,
                "folded reverse": 0.00038, "swept hinge ear": 0.0009, "release tab": 0.0009}.get(key, 0.000045)
    weld = mods.new("18 • Close small corners", "WELD")
    weld.merge_threshold = distance
    mods.move(len(mods) - 1, 0)
    clean = mods.new("18 • Clean planar runs", "DECIMATE")
    clean.decimate_type = "DISSOLVE"
    clean.angle_limit = 0.012
    clean.delimit = {"NORMAL", "UV"} if key in {"diamond dial cut", "ceramic shell"} else {"NORMAL"}
    mods.move(len(mods) - 1, 1)
    tri = mods.new("18 • Final triangles", "TRIANGULATE")
    tri.ngon_method = tri.quad_method = "BEAUTY"
    tri.keep_custom_normals = True


def lite_segments(targets):
    """Spend the reduced bevel budget on broad silhouettes."""
    for ob in targets:
        if ob.type != "MESH":
            continue
        key = piece(ob)
        for mod in list(ob.modifiers):
            if mod.type == "BEVEL":
                if key in {"sculpted control shoulder", "scalloped saddle", "faceted bottom shoulder",
                           "chamfered touch key", "scalloped bezel", "release tab", "ceramic shell",
                           "dished cap face", "rounded battery root", "fluted collar"}:
                    mod.segments = 1
                else:
                    ob.modifiers.remove(mod)
            elif mod.type == "DECIMATE" and key not in {"low tint glass", "single piece tube", "printed alert"}:
                mod.angle_limit = {"dished cap face": 0.055, "ceramic shell": 0.035}.get(key, 0.119)
                mod.delimit = {"NORMAL", "UV"}
    bpy.context.view_layer.update()


def marking(ob):
    """Drape the original live lettering over the cylindrical artwork."""
    sub = ob.modifiers.new("18 • Follow the curve", "SUBSURF")
    sub.subdivision_type = "SIMPLE"
    sub.levels = sub.render_levels = 1
    wrap = ob.modifiers.new("18 • Surface lettering", "SHRINKWRAP")
    wrap.wrap_method = "PROJECT"
    wrap.use_negative_direction = True
    wrap.use_positive_direction = False
    wrap.use_project_z = True
    wrap.project_limit = 0.04
    wrap.offset = 0.00028
    wrap.target = bpy.data.objects[SHELL]
    tri = ob.modifiers.new("18 • Letter triangles", "TRIANGULATE")
    tri.quad_method = tri.ngon_method = "BEAUTY"
    tri.keep_custom_normals = True


def prepare():
    bpy.ops.wm.open_mainfile(filepath=str(MODELS / "CSAW_17.blend"), use_scripts=False)
    bpy.context.scene.frame_set(1)
    targets = objects()
    # Tilt the entire decorative emblem together so that its lower half clears the curved band.
    center = bpy.data.objects["Socket head.019"].matrix_world.translation.copy()
    turn = (Matrix.Translation(center + Vector((0, -0.001, 0.0008))) @ Matrix.Rotation(-0.58, 4, "X")
            @ Matrix.Translation(-center))
    for name in STUD:
        ob = bpy.data.objects[name]
        ob.matrix_world = turn @ ob.matrix_world
    bpy.context.view_layer.update()
    for ob, key in targets.items():
        if ob.type == "FONT" and key == ETCH:
            marking(ob)
        if ob.type == "MESH":
            refine(ob)
            if key in LOOKS:
                paint_mesh(ob, UV, project)
    bpy.context.view_layer.update()
    return targets


def corners(ob, pivot, dg):
    return evaluated_corners(ob, pivot, dg, UV, export_uv)


def materials(folder, targets):
    master = surface_material(folder, LOOKS[OPTIC, "30 • R4 / matte graphite"][0], MAPS, "18",
                              (0.022, 0.024, 0.027, 1), True)
    variants = {key: master.copy() for key in list(LOOKS)[1:]}
    variants[next(iter(LOOKS))] = master
    for key, (name, tint, rough, metal) in LOOKS.items():
        mat = variants[key]
        mat.name = name
        tree = mat.node_tree
        shader = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
        mat.diffuse_color = (0.022 * tint, 0.024 * tint, 0.027 * tint, 1)
        if key[1] == "20 • Optical glass":
            mat.diffuse_color = (0.12, 0.04, 0.03, ALPHA)
            shader.inputs["Alpha"].default_value = ALPHA
            mat.surface_render_method = "DITHERED"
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
    for key, (name, color, rough, metal) in DETAILS.items():
        mat = variants[key] = bpy.data.materials.new(name)
        shader = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        mat.diffuse_color = shader.inputs["Base Color"].default_value = (*color, 1)
        mat.roughness = shader.inputs["Roughness"].default_value = rough
        mat.metallic = shader.inputs["Metallic"].default_value = metal
    for ob, key in targets.items():
        if key in variants:
            ob.data.materials[0] = variants[key]


def plain_corners(ob, pivot, dg):
    values = evaluated_corners(ob, pivot, dg)
    if ob.type == "FONT":
        # Blender can link the baselines of adjacent glyphs with collinear triangles.
        tri = values.reshape(-1, 3, 6)
        xyz = tri[:, :, :3].astype(float)
        cross = np.cross(xyz[:, 1] - xyz[:, 0], xyz[:, 2] - xyz[:, 0])
        keep = np.sum(cross * tri[:, :, 3:].mean(axis=1), axis=1) > 0
        assert np.linalg.norm(cross[~keep], axis=1).max(initial=0) < 1e-9, ob.name
        values = tri[keep].reshape(-1, 6)
    return values


def export_material(key, tex):
    if key in DETAILS:
        name, color, rough, metal = DETAILS[key]
        pbr = {"baseColorFactor": [*color, 1], "metallicFactor": metal, "roughnessFactor": rough}
        return {"name": name, "doubleSided": True, "pbrMetallicRoughness": pbr}
    name, tint, rough, metal = LOOKS[key]
    glass = key[1] == "20 • Optical glass"
    pbr = {"baseColorTexture": {"index": tex}, "baseColorFactor": [tint, tint, tint, ALPHA if glass else 1],
           "metallicFactor": metal, "roughnessFactor": rough, "metallicRoughnessTexture": {"index": tex + 1}}
    mat = {"name": name, "doubleSided": True, "pbrMetallicRoughness": pbr, "normalTexture": {"index": tex + 2}}
    if glass:
        mat["alphaMode"] = "BLEND"
    return mat


def build_glb(out, suffix, targets):
    data, blocks = load_glb(MODELS / f"CSAW_17{suffix}.glb")
    dg = bpy.context.evaluated_depsgraph_get()
    tex = embed_maps(data, blocks, out / "surface", MAPS)
    mats = data["materials"]
    replaced = set()
    for mesh in data["meshes"]:
        group = mesh["name"]
        if group not in {OPTIC, CAN}:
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
            if key not in LOOKS and key not in DETAILS:
                continue
            if any(m is not mesh and any(q["material"] == slot for q in m["primitives"]) for m in data["meshes"]):
                slot = p["material"] = len(mats)
                mats.append({})
            mats[slot] = export_material(key, tex)
    assert replaced == LOOKS.keys() | PLAIN
    root = next(n for n in data["nodes"] if n["name"] == "CSAW")
    root["extras"]["purpose"] = bpy.data.objects["CSAW"]["purpose"]
    data["asset"]["generator"] += " + CSAW optics18"
    save_glb(out / f"CSAW_18{suffix}.glb", data, blocks)


def save_project(out):
    bpy.context.scene.name = "CSAW   /   18"
    bpy.data.objects["CSAW"]["purpose"] = "CSAW 18 · optic and suppressor · exterior game art"
    note = bpy.data.texts["00 • 开始审阅"]
    previous = note.as_string()
    note.clear()
    note.write("CSAW　/　18　瞄准镜与消音器　·　待评审\n"
               "第 1 帧在材质预览下观察 01 组镜片。旋转视角，查看暖色前镜、偏冷的后镜和原有红点。\n"
               "09 组筒身保留可编辑文字。看斜光下的颗粒、字样贴合及深色端面。\n"
               "离线对照页在项目的 viewer/optic.html。\n\n" + previous)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                view = area.spaces.active.region_3d
                view.view_location = Vector((-1.92, 0, 0.3))
                view.view_rotation = Vector((0.42, -1, -0.23)).to_track_quat("-Z", "Y")
                view.view_distance = 3.27
                view.view_perspective = "ORTHO"
    bpy.context.view_layer.objects.active = bpy.data.objects["R4 • single piece tube"]
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "CSAW_18.blend"), compress=True, relative_remap=False)


def main():
    if not bpy.app.background:
        raise RuntimeError("Use background Blender to avoid replacing the open document.")
    renders = ROOT / "renders"
    renders.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="optics18-", dir=renders))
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
