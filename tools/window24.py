"""Rebuild the V24 window and dust cover from V23 in background Blender."""
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector
from mathutils.geometry import delaunay_2d_cdt
from mathutils.kdtree import KDTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from artwork import (batch, embed_maps, evaluated_corners, load_glb, paint_mesh, replace_streams,
                     save_glb, surface_material)
from contour22 import keep_receiver
from finish24 import LID, MAPS, PORT, UPPER, UV, export_uv, make_maps, project, tag

MODELS = ROOT / "models"
BASE = MODELS / "CSAW_23.blend"
# Old upper receiver primitives also contain faces outside the window.
SHARED = {"65": ("06D01", 332), "61": ("06D02", 268), "64": ("06D03", 708), "04": ("06D04", 332)}
MARGINS = {"88": 1650, "94": 1480}
MODULES = (UPPER, LID, PORT)

# Each entry retains a distinct response under grazing light while sharing one UV atlas.
LOOKS = {
    (UPPER, "frame"): ("24 • Window / rolled border", 1, 0.96, 1),
    (UPPER, "recess"): ("24 • Window / recess", 0.36, 1, 0.52),
    (UPPER, "90"): ("24 • Hinge / long rolls", 0.66, 1, 0.94),
    (UPPER, "94"): ("24 • Hinge / split rings", 0.38, 1, 0.92),
    (UPPER, "93"): ("24 • Hinge / end caps", 0.62, 1, 1),
    (UPPER, "22"): ("24 • Hinge / dark core", 0.71, 1, 0.96),
    (LID, "90"): ("24 • Liner / raised rim", 0.84, 0.95, 1),
    (LID, "91"): ("24 • Liner / return", 0.36, 1, 0.85),
    (LID, "95"): ("24 • Liner / transition", 0.73, 1, 0.86),
    (LID, "89"): ("24 • Liner / recessed panels", 0.474, 1, 0.775),
    (LID, "92"): ("24 • Liner / curved centre", 0.435, 1, 0.96),
    (LID, "93"): ("24 • Liner / rolled trim", 0.7, 0.97, 1),
    (LID, "65"): ("24 • Liner / shadow", 0.152, 1, 0.86),
    (PORT, "81"): ("24 • Port / brushed field", 0.72, 1, 1),
    (PORT, "82"): ("24 • Port / satin facet", 0.91, 1, 1),
    (PORT, "83"): ("24 • Port / letter panel", 0.91, 1, 0.93),
    (PORT, "84"): ("24 • Port / shoulder", 0.77, 0.99, 1),
    (PORT, "85"): ("24 • Port / interrupted shadow", 0.725, 1, 1),
    (PORT, "86"): ("24 • Port / flute", 0.735, 1, 1),
    (PORT, "87"): ("24 • Port / round lip", 1, 0.8, 1),
    (PORT, "96"): ("24 • Port / dark roll", 0.7, 1, 0.98),
    (PORT, "65"): ("24 • Port / centre shade", 0.26, 1, 0.7),
    (PORT, "04"): ("24 • Port / glint", 1, 0.85, 0.89),
}
# Preserve the four V13 texture slots, the surface UVs and their original specular settings.
# Values are linear tint, roughness multiplier, metallic factor and micro-normal strength.
TONES = {
    "96": ((0.043, 0.047, 0.052), 0.512, 0.65, 0.358),
    "97": ((0.078, 0.083, 0.089), 0.437, 0.7, 0.302),
    "98": ((0.147, 0.153, 0.157), 0.38, 0.746, 0.216),
    "99": ((0.021, 0.023, 0.027), 0.49, 0.71, 0.332),
    "54": ((0.009, 0.011, 0.013), 0.535, 0.601, None),
}


def objects():
    result = {}
    for module in MODULES:
        for ob in bpy.data.objects[module].children:
            if module == UPPER and not ob.name.startswith(("06D", "08H", "Cover • hinge")):
                continue
            k = tag(ob)
            if k != "06D05":
                assert k not in result
                result[k] = ob
    assert len(result) == 32
    return result


def mapped_parts(targets):
    return {k: ob for k, ob in targets.items() if k not in {"13D01", "05R07"}}


def routes(targets):
    """Keep submeshes for different coatings of the same continuous artwork."""
    result = {}
    reverse = {v[0]: k[1] for k, v in LOOKS.items()}
    for key, ob in mapped_parts(targets).items():
        for i, mat in enumerate(ob.data.materials):
            part = reverse.get(mat.name, mat.name[:2])
            if key.startswith("06D"):
                part = "frame" if key in {"06D02", "06D04"} else "recess"
            if ob.parent.name == LID:
                if part == "88":
                    part = "91"
                if part == "94":
                    part = "65"
            if key == "08C01" and part == "97":
                # The inherited palette includes an unused slot.
                assert not any(f.material_index == i for f in ob.data.polygons)
                continue
            result[ob, i] = (ob.parent.name, part)
    assert set(result.values()) == LOOKS.keys()
    return result


def materials(folder, targets):
    first = next(iter(LOOKS))
    master = surface_material(folder, LOOKS[first][0], MAPS, "24", (0.034, 0.038, 0.043, 1), True)
    variants = {key: master if key == first else master.copy() for key in LOOKS}
    for key, (name, tint, rough, metal) in LOOKS.items():
        mat = variants[key]
        mat.name = name
        tree = mat.node_tree
        shader = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
        value = (0.07 if key[0] == PORT else 0.043) * tint
        mat.diffuse_color = (value, value * 1.05, value * 1.09, 1)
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
    for (ob, index), role in routes(targets).items():
        ob.data.materials[index] = variants[role]
    for key in ("13D01", "05R07"):
        for mat in targets[key].data.materials:
            if mat.name[:2] not in TONES:
                continue
            assert mat.users == 1
            rgb, rough, metal, strength = TONES[mat.name[:2]]
            nodes = {n.type: n for n in mat.node_tree.nodes}
            shader = nodes["BSDF_PRINCIPLED"]
            mat.diffuse_color = (*rgb, 1)
            shader.inputs["Metallic"].default_value = metal
            if strength is None:
                shader.inputs["Base Color"].default_value = (*rgb, 1)
                shader.inputs["Roughness"].default_value = rough
            else:
                nodes["MIX_RGB"].inputs[1].default_value = (*rgb, 1)
                nodes["MATH"].inputs[1].default_value = rough
                nodes["NORMAL_MAP"].inputs["Strength"].default_value = strength


# Widths and sampling are in scene units, chosen for close-up shading on these particular meshes.
WIDTHS = {
    "06D01": 0.00067, "06D02": 0.00278, "06D03": 0.00086, "06D04": 0.00116,
    "08H01": 0.00246, "08H02": 0.00246, "08H03": 0.00072, "08H04": 0.00158, "shaft": 0.0016,
    "08E12": 0.00256, "08E04": 0.00165, "08E08": 0.00085, "08E11": 0.00112,
    "08E09": 0.00032, "08E10": 0.00021,
    "08C02": 0.00123, "08C03": 0.00064, "08C04": 0.00032, "08C05": 0.00034,
    "08C06": 0.00016, "08C07": 0.00012,
}


def inset(ob, key):
    """Keep the window's face in place. Fit the inner relief between the lip and the cover."""
    origin = ob.matrix_world.translation
    if key in {"06D02", "06D03"}:
        front, depth = (0.1583, 0.0332) if key == "06D02" else (0.15265, 0.0153)
        ob.delta_scale.y = (front - 0.15093) / depth
        ob.delta_location.y = (front - origin.y) * (1 - ob.delta_scale.y)
    if key.startswith("08E") and 3 <= int(key[3:]) <= 10:
        ob.delta_scale.z = 0.758
        ob.delta_location.z = (0.011 - origin.z) * (1 - ob.delta_scale.z)
        if key not in {"08E03", "08E04", "08E08"}:
            ob.delta_scale.y = 0.412
            ob.delta_location.y = (0.1658 - origin.y) * (1 - ob.delta_scale.y)


def refine(ob, key):
    inset(ob, key)
    if key in {"08C01", "08E05", "08E06"}:
        # Remove stray splits on the front grid only, leaving the return and rear perimeter sharp.
        mesh = ob.data
        if key == "08C01":
            assert len(mesh.vertices) == 2 * 35 * 144
        for edge in mesh.edges:
            if key != "08C01" or all(0 < i // 144 < 34 and 0 < i % 144 < 143 for i in edge.vertices):
                edge.use_edge_sharp = False
        if key == "08E05":
            ob.modifiers[1].show_viewport = ob.modifiers[1].show_render = False
            ob.modifiers[0].harden_normals = False
    if key in {"08C01", "08E01", "08E02", "08E03", "08E07", "08E13"}:
        return
    mods = ob.modifiers
    if key == "06D02":
        bevel = mods.new("24 • Window lip", "BEVEL")
        normals = mods.new("24 • Window normals", "WEIGHTED_NORMAL")
        normals.keep_sharp = True
        bevel.harden_normals = True
    else:
        bevel, normals = mods
    assert bevel.type == "BEVEL" and normals.type == "WEIGHTED_NORMAL"
    clean = mods.new("24 • Remove diagonals", "DECIMATE")
    clean.decimate_type = "DISSOLVE"
    clean.angle_limit = 0.017
    clean.delimit = {"NORMAL", "UV"}
    mods.move(2, 0)
    tri = mods.new("24 • Triangle order", "TRIANGULATE")
    tri.quad_method = tri.ngon_method = "BEAUTY"
    tri.keep_custom_normals = True
    bevel.loop_slide = False
    bevel.angle_limit = 0.7
    bevel.width = WIDTHS.get(key, bevel.width)
    if key in {"06D02", "08H01", "08H02", "08E12"}:
        bevel.segments = 4
    elif key in {"06D01", "08C07", "08E08", "08H03", "shaft"}:
        bevel.segments = 2
    else:
        bevel.segments = 3


def lite_segments(targets):
    for key, ob in mapped_parts(targets).items():
        if len(ob.modifiers) != 4:
            continue
        clean, bevel, _, _ = ob.modifiers
        assert clean.type == "DECIMATE" and bevel.type == "BEVEL"
        if key.startswith(("08H", "08C")) or key in {"shaft", "08E12", "08E09", "08E10"}:
            clean.angle_limit = 0.12
        bevel.segments = 2 if bevel.segments == 4 else 1
        bevel.width *= 0.94
    bpy.context.view_layer.update()


def flat_back(rows):
    """Thin the invisible planar grid only. Preserve every seam vertex and the complete visible surface."""
    faces = rows.reshape(-1, 3, rows.shape[1])
    flat = np.all(faces[:, :, 2] == faces[:, :, 2].max(), axis=1)
    assert flat.sum() == 9724
    vertices, pick = np.unique(faces[flat].reshape(-1, rows.shape[1])[:, :3], axis=0, return_index=True)
    assert len(vertices) == 5040
    values = faces[flat].reshape(-1, rows.shape[1])[pick]
    edge = np.any((vertices[:, :2] == vertices[:, :2].min(axis=0)) |
                  (vertices[:, :2] == vertices[:, :2].max(axis=0)), axis=1)
    assert edge.sum() == 354
    # A few interior samples avoid long thin triangles spanning the width of the panel.
    cells = np.floor(vertices[~edge, :2] / 0.012)
    chosen = np.unique(cells, axis=0, return_index=True)[1]
    subset = np.vstack((values[edge], values[~edge][chosen]))
    pts = [tuple(v) for v in subset[:, :2]]
    coords, _, triangles, sources, _, _ = delaunay_2d_cdt(pts, [], [], 0, 1e-7, True)
    assert len(coords) == len(pts) and all(len(i) == 1 for i in sources)
    ids = np.array(sources).ravel()[triangles]
    back = subset[ids]
    a, b, c = back[:, :, :3].transpose(1, 0, 2)
    assert np.all(np.cross(b - a, c - a)[:, 2] > 0)
    return np.concatenate((faces[~flat], back)).reshape(-1, rows.shape[1])


def bounds_for_frame(targets):
    bounds = {}
    for key, _ in SHARED.values():
        ob = targets[key]
        xyz = np.array([ob.matrix_world @ v.co for v in ob.data.vertices])
        bounds[ob.name] = xyz.min(axis=0), xyz.max(axis=0)
    return bounds


def gather(targets, pivots, dg, lite):
    """Group by coating in evaluated triangle order, including split materials on a single mesh."""
    roles = routes(targets)
    batches = {role: [] for role in LOOKS}
    for key, ob in mapped_parts(targets).items():
        faces = evaluated_corners(ob, pivots[ob.parent.name], dg, UV, export_uv).reshape(-1, 3, 8)
        slots = np.array([t.material_index for t in ob.evaluated_get(dg).data.loop_triangles])
        labels = {i: roles[ob, i] for i in np.unique(slots)}
        assert len(faces) == len(slots)
        for role in dict.fromkeys(labels.values()):
            ids = [i for i, group in labels.items() if group == role]
            rows = faces[np.isin(slots, ids)].reshape(-1, 8)
            if lite and key == "08C01" and role == (PORT, "96"):
                rows = flat_back(rows)
            batches[role].append((key, rows))
    assert all(batches.values())
    return batches


def export_material(key, tex):
    name, tint, rough, metal = LOOKS[key]
    pbr = {"baseColorTexture": {"index": tex}, "baseColorFactor": [tint, tint, tint, 1],
           "metallicFactor": metal, "roughnessFactor": rough, "metallicRoughnessTexture": {"index": tex + 1}}
    return {"name": name, "doubleSided": True, "pbrMetallicRoughness": pbr, "normalTexture": {"index": tex + 2}}


def retained_faces(ob, name, pivot, positions, dg):
    """Identify the V13 outer cover inside two older batches shared with the inner fields."""
    slot = ob.data.materials.find(name)
    assert slot >= 0
    xyz = evaluated_corners(ob, pivot, dg).reshape(-1, 3, 6)
    faces = xyz[[t.material_index == slot for t in ob.data.loop_triangles], :, :3]
    vertices = np.unique(faces.reshape(-1, 3), axis=0)
    tree = KDTree(len(vertices))
    for i, pt in enumerate(vertices):
        tree.insert(pt, i)
    tree.balance()
    distances = np.array([tree.find(pt)[2] for pt in positions])
    selected = (distances.reshape(-1, 3) < 1e-6).all(axis=1)
    assert selected.sum() == len(faces) == MARGINS[name[:2]]
    return selected


def keep_margin(data, blocks, p, ob, name, pivot, dg):
    def unpack(i, dtype):
        acc = data["accessors"][i]
        assert not acc.get("byteOffset") and "byteStride" not in data["bufferViews"][acc["bufferView"]]
        return np.frombuffer(blocks[acc["bufferView"]], dtype).reshape(acc["count"], -1)

    pos = unpack(p["attributes"]["POSITION"], "<f4")
    nor = unpack(p["attributes"]["NORMAL"], "<f4")
    idx = unpack(p["indices"], "<u2").ravel()
    selected = retained_faces(ob, name, pivot, pos[idx], dg)
    used, remap = np.unique(idx.reshape(-1, 3)[selected].ravel(), return_inverse=True)
    replace_streams(data, blocks, p, (pos[used], nor[used], None, None, remap.ravel().astype("<u2")))


def append_surface(data, blocks, mesh, arrays, material):
    """Only the two window coatings need additional primitives."""
    def allocate(indices=False):
        index = len(data["accessors"])
        data["accessors"].append({"bufferView": len(blocks), "componentType": 5123 if indices else 5126,
                                  "type": "SCALAR" if indices else "VEC3"})
        data["bufferViews"].append({"buffer": 0, "target": 34963 if indices else 34962})
        blocks.append(b"")
        return index

    p = {"attributes": {"POSITION": allocate(), "NORMAL": allocate()}, "indices": allocate(True),
         "material": len(data["materials"]), "extras": {"artZone": "upper"}}
    data["materials"].append(material)
    mesh["primitives"].append(p)
    replace_streams(data, blocks, p, arrays)


def build_glb(out, suffix, targets, bounds):
    data, blocks = load_glb(MODELS / f"CSAW_23{suffix}.glb")
    dg = bpy.context.evaluated_depsgraph_get()
    tex = embed_maps(data, blocks, out / "surface", MAPS)
    mats = data["materials"]
    pivots = {n["name"]: n["translation"] for n in data["nodes"] if n["name"] in MODULES}
    batches = gather(targets, pivots, dg, bool(suffix))

    def arrays(role):
        return batch([rows for _, rows in batches.pop(role)], None, None, lambda rows, *_: rows)

    updated = set()
    for group in MODULES:
        mesh, = (m for m in data["meshes"] if m["name"] == group)
        for p in mesh["primitives"]:
            slot = p["material"]
            name = mats[slot]["name"]
            code = name[:2]
            role = group, code
            if group == UPPER and code in SHARED:
                key, count = SHARED[code]
                removed = keep_receiver(data, blocks, p, pivots[group], bounds, (targets[key].name,))
                assert removed == count
            elif group == LID and code in MARGINS:
                keep_margin(data, blocks, p, targets["13D01"], name, pivots[group], dg)
            elif (group == LID and code in TONES) or (group == PORT and code == "54"):
                rgb, rough, metal, strength = TONES[code]
                assert sum(q["material"] == slot for m in data["meshes"] for q in m["primitives"]) == 1
                mats[slot]["pbrMetallicRoughness"].update(baseColorFactor=[*rgb, 1],
                                                        roughnessFactor=rough, metallicFactor=metal)
                if strength is not None:
                    mats[slot]["normalTexture"]["scale"] = strength
            elif role in LOOKS:
                replace_streams(data, blocks, p, arrays(role))
                if any(m is not mesh and any(q["material"] == slot for q in m["primitives"]) for m in data["meshes"]):
                    slot = p["material"] = len(mats)
                    mats.append({})
                mats[slot] = export_material(role, tex)
            else:
                continue
            assert "targets" not in p and role not in updated
            updated.add(role)
        if group == UPPER:
            for role in ((UPPER, "frame"), (UPPER, "recess")):
                append_surface(data, blocks, mesh, arrays(role), export_material(role, tex))
    assert not batches and len(updated) == 32
    root = next(n for n in data["nodes"] if n["name"] == "CSAW")
    root["extras"]["purpose"] = bpy.data.objects["CSAW"]["purpose"]
    data["asset"]["generator"] += " + CSAW window24"
    save_glb(out / f"CSAW_24{suffix}.glb", data, blocks)


def save_project(out):
    bpy.context.scene.name = "CSAW   /   24"
    bpy.data.objects["CSAW"]["purpose"] = "CSAW 24 · ejection port and dust cover · exterior game art"
    note = bpy.data.texts["00 • 开始审阅"]
    previous = note.as_string()
    note.clear()
    note.write("CSAW　/　24　抛壳口与防尘盖　·　待评审\n"
               "第 1 帧看盖板外侧和卷边，第 200 帧看窗框、暗字、斜纹与内侧压边。\n"
               "展开 02 组找 06D 和 08H，13 组看防尘盖，20 组看窗内表面。\n"
               "离线对照页在项目的 viewer/window.html。\n\n" + previous)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                view = area.spaces.active.region_3d
                view.view_location = Vector((0.21, 0.19, 0.025))
                view.view_rotation = Vector((-0.23, 1, 0.17)).to_track_quat("-Z", "Y")
                view.view_distance = 1.25
                view.view_perspective = "ORTHO"
    bpy.context.view_layer.objects.active = objects()["13D01"]
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "CSAW_24.blend"), compress=True, relative_remap=False)


def main():
    if not bpy.app.background:
        raise RuntimeError("Use background Blender to avoid replacing the open document.")
    renders = ROOT / "renders"
    renders.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="window24-", dir=renders))
    folder = out / "surface"
    folder.mkdir()
    bpy.ops.wm.open_mainfile(filepath=str(BASE), use_scripts=False)
    bpy.context.scene.frame_set(1)
    targets = objects()
    bounds = bounds_for_frame(targets)
    mapped = mapped_parts(targets)
    for key, ob in mapped.items():
        refine(ob, key)
    bpy.context.view_layer.update()
    for ob in mapped.values():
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
