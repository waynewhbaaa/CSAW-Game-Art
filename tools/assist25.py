"""Rebuild the V25 assist and deflector artwork using the V24 game asset."""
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
from window24 import append_surface
from finish25 import AXIS, CENTER, MAPS, RADIAL, UV, UPPER, export_uv, make_maps, project, radial, tag

MODELS = ROOT / "models"
BASE = MODELS / "CSAW_24.blend"
# V24 also uses these three material slots outside the two details. Identify connected pieces by bounds.
SHARED = {
    "05 • Recess": (("06A03", "06A09", "06A12"), 1768),
    "16 • Black / cool trim": (("06A08", "06A16"), 1632),
    "04 • Parkerized steel": (("06A17",), 1152),
}
REPLACE = {"64 • Soft shadow": "pocket", "61 • Satin black": "housing", "62 • Gunmetal": "cap",
           "63 • Satin rings": "rim", "65 • Port shadow": "dot", "75 • Graphite wedge": "wedge"}
PARTS = {
    "plate": ("06A02",),
    "pocket": ("06A01", "06A03", "07F02"),
    "housing": ("06A05", "06A06"),
    "joint": ("06A07", "06A09"),
    "trim": ("06A08", "06A17"),
    "shaft": ("06A10",),
    "rim": ("06A11", "07F03"),
    "dot": ("06A12", "07F04"),
    "cap": ("06A13",),
    "valley": ("06A14", "06A15"),
    "center": ("06A16",),
    "wedge": ("07F01",),
}
LOOKS = {
    "plate": ("25 • Assist / backing", 0.84, 1, 0.92),
    "pocket": ("25 • Assist / reveal", 0.53, 1, 0.72),
    "housing": ("25 • Assist / fairing", 0.82, 1, 1),
    "joint": ("25 • Assist / recessed collar", 0.37, 1, 0.9),
    "trim": ("25 • Assist / satin rims", 0.88, 0.93, 1),
    "shaft": ("25 • Assist / sleeve", 0.85, 1, 1),
    "rim": ("25 • Assist / spot rim", 0.92, 0.93, 1),
    "dot": ("25 • Assist / dark spot", 0.37, 1, 0.91),
    "cap": ("25 • Assist / turned face", 0.78, 1, 1),
    "valley": ("25 • Assist / grooves", 0.39, 1, 0.94),
    "center": ("25 • Assist / centre", 0.74, 1, 0.96),
    "wedge": ("25 • Deflector / graphite", 0.86, 1, 0.93),
}


def materials(folder, targets):
    first = next(iter(LOOKS))
    master = surface_material(folder, LOOKS[first][0], MAPS, "25", (0.034, 0.038, 0.043, 1), True)
    variants = {key: master if key == first else master.copy() for key in LOOKS}
    for key, (name, tint, rough, metal) in LOOKS.items():
        mat = variants[key]
        mat.name = name
        tree = mat.node_tree
        shader = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
        value = (0.065 if key in {"cap", "shaft", "trim"} else 0.043) * tint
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
    for role, keys in PARTS.items():
        for key in keys:
            mesh = targets[key].data
            assert mesh.users == 1
            for i in range(len(mesh.materials)):
                mesh.materials[i] = variants[role]


def objects():
    result = {}
    for ob in bpy.data.objects[UPPER].children:
        if ob.name.startswith(("06A", "07F")):
            key = tag(ob)
            if key != "06A04":  # Retain the thin V16 highlight along the bottom of the plate.
                assert key not in result
                result[key] = ob
    assert len(result) == 20
    return result


def tuck_plate(ob):
    """Keep the window end fixed. Remove a thin backing sliver that peeks through the fairing."""
    origin = ob.matrix_world.translation.x
    left = min((ob.matrix_world @ v.co).x for v in ob.data.vertices)
    ob.delta_scale.x = 0.993
    ob.delta_location.x = (left - origin) * (1 - ob.delta_scale.x)


def align_mark(targets):
    """Seat both parts of the small side mark on the same tangent plane."""
    rim = targets["06A11"]
    loc = np.array(rim.matrix_world.translation)
    p = np.array([rim.matrix_world @ v.co for v in rim.data.vertices])
    normal = np.linalg.eigh(np.cov(p.T))[1][:, 0]
    normal *= np.sign(normal[1])
    delta = loc - CENTER
    out = delta - (delta @ AXIS) * AXIS
    out /= np.linalg.norm(out)
    rot = Vector(normal).rotation_difference(Vector(out))
    for key in ("06A11", "06A12"):
        ob = targets[key]
        depth = 0 if key == "06A11" else 0.00133
        ob.delta_rotation_euler = rot.to_euler()
        ob.delta_scale = (0.915,) * 3
        ob.delta_location = loc + depth * out - np.array(ob.matrix_world.translation)


WIDTHS = {"06A01": 0.00078, "06A02": 0.00316, "06A03": 0.00077, "06A11": 0.00072,
          "06A12": 0.00032, "07F02": 0.00054, "07F03": 0.00048, "07F04": 0.00015}


def opening(ob):
    """Trace the front of the small inset only. Leave every outside edge of the wedge in place."""
    mesh = ob.data
    pts = np.array([ob.matrix_world @ v.co for v in mesh.vertices])
    x, y, z = pts.T
    band = (x > 0.642) & (x < 0.736) & (y > 0.21) & (y < 0.228) & (z > -0.04) & (z < 0.0035)
    edge_ids = [e.index for e in mesh.edges if e.use_edge_sharp and band[list(e.vertices)].all()]
    ends = np.array([mesh.edges[i].vertices[:] for i in edge_ids])
    path, counts = np.unique(ends, return_counts=True)
    assert len(path) == 42 and np.all(counts == 2)
    group = ob.vertex_groups.new(name="25 • Inset lip")
    group.add(np.flatnonzero(band).tolist(), 1.0, "REPLACE")
    attr = mesh.attributes.new("bevel_weight_edge", "FLOAT", "EDGE")
    for i in edge_ids:
        attr.data[i].value = 1
    weld = ob.modifiers.new("25 • Small lip splits", "WELD")
    weld.merge_threshold = 0.00028
    weld.vertex_group = group.name
    bevel = ob.modifiers.new("25 • Inset edge", "BEVEL")
    bevel.limit_method = "WEIGHT"
    bevel.width = 0.00078
    bevel.segments = 3
    bevel.harden_normals = True
    bevel.loop_slide = True
    tri = ob.modifiers.new("25 • Inset triangles", "TRIANGULATE")
    tri.quad_method = tri.ngon_method = "BEAUTY"
    tri.keep_custom_normals = True


def refine(key, ob):
    if key == "07F01":
        opening(ob)
        return
    if key not in WIDTHS:
        return
    mods = ob.modifiers
    bevel, normals = mods
    clean = mods.new("25 • Clean planar faces", "DECIMATE")
    clean.decimate_type = "DISSOLVE"
    clean.angle_limit = 0.015
    clean.delimit = {"NORMAL", "UV"}
    mods.move(2, 0)
    if key == "06A02":
        # Merge the shortest splits before dissolving diagonals. Otherwise the bevel pinches at the opening.
        weld = mods.new("25 • Short edges around the opening", "WELD")
        weld.merge_threshold = 0.00056
        mods.move(3, 0)
    tri = mods.new("25 • Triangle order", "TRIANGULATE")
    tri.quad_method = tri.ngon_method = "BEAUTY"
    tri.keep_custom_normals = True
    bevel.loop_slide = False
    bevel.harden_normals = True
    bevel.angle_limit = 0.72
    bevel.width = WIDTHS[key]
    bevel.segments = 4 if key in {"06A02", "06A11"} else 3
    normals.keep_sharp = True


def paint(ob):
    if not ob.data.uv_layers:
        paint_mesh(ob, UV, project)
        return
    # Two parts retain their V16 UV layer for earlier artwork.
    mesh = ob.data
    assert tag(ob) in {"06A08", "06A16"} and len(mesh.uv_layers) == 1 and mesh.users == 1
    layer = mesh.uv_layers.new(name=UV)
    xyz = np.array([ob.matrix_world @ v.co for v in mesh.vertices])
    indices = [loop.vertex_index for loop in mesh.loops]
    normals = np.array([ob.matrix_world.to_3x3() @ f.normal for f in mesh.polygons])
    uv = project(ob, xyz[indices], np.repeat(normals, [p.loop_total for p in mesh.polygons], axis=0))
    uv[:, 1] = 1 - uv[:, 1]
    layer.data.foreach_set("uv", uv.ravel())
    layer.active_render = True
    mesh.uv_layers.active = layer
    mesh.update()


def prepare(targets):
    tuck_plate(targets["06A01"])
    align_mark(targets)
    for key, ob in targets.items():
        refine(key, ob)
    bpy.context.view_layer.update()
    for ob in targets.values():
        paint(ob)
    bpy.context.view_layer.update()


def reduce_rings(ob):
    """Retain every profile step and every other angular sample. Only run after saving the source."""
    mesh = ob.data
    points = np.array([ob.matrix_world @ v.co for v in mesh.vertices])
    s, _, _, angle, radius = radial(points)
    # Identify the existing sections despite floating point noise on the slanted meshes.
    profiles, ids = np.unique(np.column_stack((s, radius)).round(4), axis=0, return_inverse=True)
    ids = ids.ravel()
    links = [set() for _ in profiles]
    hard = set()
    for edge in mesh.edges:
        a, b = ids[list(edge.vertices)]
        if a != b:
            links[a].add(b)
            links[b].add(a)
        elif edge.use_edge_sharp:
            hard.add(a)
    poles = np.flatnonzero(profiles[:, 1] == 0)
    assert len(poles) in (0, 2)
    assert all(len(n) == (1 if i in poles else 2) for i, n in enumerate(links))
    path = [int(poles[0]) if len(poles) else 0]
    while len(path) < len(links):
        path.append(min(links[path[-1]].difference(path)))
    if not len(poles):
        assert path[0] in links[path[-1]]
        path.append(path[0])

    selected, rings = [], []
    for i in range(len(profiles)):
        vs = np.flatnonzero(ids == i)
        assert len(vs) in (1, 80, 96, 112)
        vs = vs[np.argsort(angle[vs])][::2]
        rings.append(np.arange(len(selected), len(selected) + len(vs)))
        selected.extend(vs)
    faces = []
    for a, b in zip(path, path[1:]):
        va, vb = rings[a], rings[b]
        count = max(len(va), len(vb))
        for j in range(count):
            face = [va[j % len(va)], va[(j + 1) % len(va)], vb[(j + 1) % len(vb)], vb[j % len(vb)]]
            faces.append(tuple(dict.fromkeys(face)))
    xyz = points[selected] - points.mean(axis=0)
    tris = np.array([(f[0], f[j], f[j + 1]) for f in faces for j in range(1, len(f) - 1)])
    a, b, c = xyz[tris].transpose(1, 0, 2)
    if np.sum(a * np.cross(b, c)) < 0:
        faces = [f[::-1] for f in faces]
    reduced = bpy.data.meshes.new("25 • Lite / " + ob.name)
    reduced.from_pydata([mesh.vertices[i].co[:] for i in selected], [], faces)
    reduced.update()
    reduced.polygons.foreach_set("use_smooth", np.ones(len(faces), bool))
    groups = ids[selected]
    for edge in reduced.edges:
        a, b = groups[list(edge.vertices)]
        edge.use_edge_sharp = bool(a == b and a in hard)
    assert len(mesh.materials) == 1 and not ob.modifiers
    reduced.materials.append(mesh.materials[0])
    ob.data = reduced
    paint(ob)


def lite_segments(targets):
    for key, ob in targets.items():
        if key in RADIAL:
            reduce_rings(ob)
        elif key == "07F01":
            ob.modifiers[1].segments = 1
        elif key in WIDTHS:
            bevel = ob.modifiers[-3]
            bevel.segments = 2 if key in {"06A02", "06A11"} else 1
            bevel.width *= 0.94
    bpy.context.view_layer.update()


def shared_bounds(targets):
    dg = bpy.context.evaluated_depsgraph_get()
    result = {}
    for keys, _ in SHARED.values():
        for key in keys:
            xyz = evaluated_corners(targets[key], (0, 0, 0), dg)[:, [0, 2, 1]] * (1, -1, 1)
            result[key] = xyz.min(axis=0), xyz.max(axis=0)
    return result


def corners(ob, pivot, dg):
    return evaluated_corners(ob, pivot, dg, UV, export_uv)


def export_material(key, tex):
    name, tint, rough, metal = LOOKS[key]
    pbr = {"baseColorTexture": {"index": tex}, "baseColorFactor": [tint, tint, tint, 1],
           "metallicFactor": metal, "roughnessFactor": rough, "metallicRoughnessTexture": {"index": tex + 1}}
    return {"name": name, "doubleSided": True, "pbrMetallicRoughness": pbr, "normalTexture": {"index": tex + 2}}


def build_glb(out, suffix, targets, bounds):
    data, blocks = load_glb(MODELS / f"CSAW_24{suffix}.glb")
    dg = bpy.context.evaluated_depsgraph_get()
    tex = embed_maps(data, blocks, out / "surface", MAPS)
    mats = data["materials"]
    mesh, = (m for m in data["meshes"] if m["name"] == UPPER)
    pivot, = (n["translation"] for n in data["nodes"] if n["name"] == UPPER)

    def arrays(role):
        return batch([targets[k] for k in PARTS[role]], pivot, dg, corners)

    seen = set()
    for p in mesh["primitives"]:
        slot = p["material"]
        name = mats[slot]["name"]
        if name in SHARED:
            keys, count = SHARED[name]
            removed = keep_receiver(data, blocks, p, pivot, bounds, keys)
            assert removed == count
        elif name in REPLACE:
            role = REPLACE[name]
            assert sum(q["material"] == slot for m in data["meshes"] for q in m["primitives"]) == 1
            replace_streams(data, blocks, p, arrays(role))
            mats[slot] = export_material(role, tex)
        else:
            continue
        assert "targets" not in p and name not in seen
        seen.add(name)
    assert seen == SHARED.keys() | REPLACE.keys()
    for role in PARTS:
        if role not in REPLACE.values():
            append_surface(data, blocks, mesh, arrays(role), export_material(role, tex))
    root = next(n for n in data["nodes"] if n["name"] == "CSAW")
    root["extras"]["purpose"] = bpy.data.objects["CSAW"]["purpose"]
    data["asset"]["generator"] += " + CSAW assist25"
    save_glb(out / f"CSAW_25{suffix}.glb", data, blocks)


def save_project(out):
    bpy.context.scene.name = "CSAW   /   25"
    bpy.data.objects["CSAW"]["purpose"] = "CSAW 25 · forward assist and deflector · exterior game art"
    note = bpy.data.texts["00 • 开始审阅"]
    previous = note.as_string()
    note.clear()
    note.write("CSAW　/　25　复进助推器与抛壳挡块　·　待评审\n"
               "第 1 帧看端面三道环纹与套筒圆标，第 200 帧看挡块斜面和窗框交界。\n"
               "展开 02 组找 06A 与 07F。保留原来的挡块轮廓和底板下沿亮线。\n"
               "离线对照页在项目的 viewer/assist.html。\n\n" + previous)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                view = area.spaces.active.region_3d
                view.view_location = Vector((0.9, 0.275, 0.04))
                view.view_rotation = Vector((0.49, 1, 0.26)).to_track_quat("-Z", "Y")
                view.view_distance = 1.03
                view.view_perspective = "ORTHO"
    bpy.context.view_layer.objects.active = objects()["06A13"]
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "CSAW_25.blend"), compress=True, relative_remap=False)


def main():
    if not bpy.app.background:
        raise RuntimeError("Use background Blender to avoid replacing the open document.")
    renders = ROOT / "renders"
    renders.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="assist25-", dir=renders))
    folder = out / "surface"
    folder.mkdir()
    bpy.ops.wm.open_mainfile(filepath=str(BASE), use_scripts=False)
    bpy.context.scene.frame_set(1)
    targets = objects()
    bounds = shared_bounds(targets)
    prepare(targets)
    make_maps(folder, targets, bpy.context.evaluated_depsgraph_get())
    materials(folder, targets)
    save_project(out)
    build_glb(out, "", targets, bounds)
    lite_segments(targets)
    build_glb(out, "_Lite", targets, bounds)
    print("Rebuilt artwork", out)


if __name__ == "__main__":
    main()
