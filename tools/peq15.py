"""Rebuild the sand-coloured game prop on the original V14 pivots. Use background Blender."""
import math
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector
from mathutils.geometry import delaunay_2d_cdt

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from artwork import load_glb, save_glb, split_tangents, surface_material
from sand15 import MAPS, make_maps, project

MODELS = ROOT / "models"
MODULE = "10_PEQ box"
SHELL = "PEQ • housing"
BRASS = "14 • Worn brass"
RUBY = "19 • Ruby coating"
FINISH = "15 • PEQ / sand finish"
GLASS = "15 • PEQ / smoked garnet"
GLAZED = {"PEQ • lens", "PEQ • laser glass.001"}
PARTS = {
    "09 • PEQ / field tan": [SHELL, "PEQ • nose", "PEQ • rubber switch"],
    "11 • PEQ / edge": ["PEQ • secondary foil"],
    BRASS: ["PEQ • ferrule" + suffix for suffix in ("", ".001", ".002", ".003")],
}
PALETTE = {
    "09 • PEQ / field tan": ((0.247, 0.190, 0.129), 0.025, 0.54),
    "10 • PEQ / raised panels": ((0.303, 0.240, 0.165), 0.035, 0.50),
    "11 • PEQ / edge": ((0.131, 0.095, 0.066), 0.060, 0.57),
    GLASS: ((0.055, 0.014, 0.020), 0.53, 0.13),
}


def contour(points, z):
    ring = points[np.isclose(points[:, 2], z), :2]
    ring = ring[np.argsort(np.arctan2(*(ring - ring.mean(axis=0)).T[::-1]))]
    # One almost coincident pair on the inherited silhouette clamped the entire bevel.
    ring = ring[np.linalg.norm(ring - np.roll(ring, 1, axis=0), axis=1) > 0.00045]
    edges = np.roll(ring, -1, axis=0) - ring
    normals = edges[:, [1, 0]] * [1, -1] / np.linalg.norm(edges, axis=1)[:, None]
    prev = np.roll(normals, 1, axis=0)
    miters = (prev + normals) / (1 + (prev * normals).sum(axis=1, keepdims=True))
    return ring, miters, miters / np.linalg.norm(miters, axis=1)[:, None]


def housing(ob, lite):
    """Roll the old silhouette and its circular recess independently, then bridge the flat top."""
    source = np.array([ob.matrix_world @ v.co for v in ob.data.vertices])
    bottom, seat, top = np.unique(source[:, 2].round(5))
    outside = contour(source, bottom)
    inside = contour(source, seat)
    assert (len(outside[0]), len(inside[0])) == (30, 48)
    if lite:
        inside = tuple(values[::2] for values in inside)
    points, normals, faces = [], [], []

    def strip(profile, lower, upper, segments, hollow=False):
        ring, miter, direction = profile
        old = None
        for end, (z, radius) in enumerate((lower, upper)):
            for t in np.linspace(0, 1, segments[end] + 1):
                angle = (t if end else 1 - t) * math.pi / 2
                c, s = math.cos(angle), math.sin(angle)
                dz = 1 if end else -1
                sign = -1 if hollow else 1
                xy = ring - (dz if hollow else 1) * sign * radius * (1 - c) * miter
                ids = list(range(len(points), len(points) + len(ring)))
                points.extend((x, y, z - dz * radius * (1 - s)) for x, y in xy)
                normals.extend((x, y, s if hollow else dz * s) for x, y in sign * c * direction)
                if old is None:
                    faces.append(ids if hollow else ids[::-1])
                else:
                    for i in range(len(ids)):
                        quad = (old[i - 1], old[i], ids[i], ids[i - 1])
                        faces.append(quad[::-1] if hollow else quad)
                old = ids
        return old

    outer = strip(outside, (bottom, 0.016), (top, 0.0195), (1, 2) if lite else (4, 5))
    inner = strip(inside, (seat, 0.003), (top, 0.0045), (1, 1) if lite else (2, 3), True)
    ids = outer + inner
    border = [(i - 1 if i > start else stop - 1, i)
              for start, stop in [(0, len(outer)), (len(outer), len(ids))]
              for i in range(start, stop)]
    flat = [Vector(points[i][:2]) for i in ids]
    _, _, tris, orig, _, _ = delaunay_2d_cdt(flat, border, [], 0, 1e-7)
    assert len(orig) == len(ids) and all(len(v) == 1 for v in orig)
    for tri in tris:
        a, b, c = [orig[i][0] for i in tri]
        if min(a, b, c) >= len(outer):
            continue
        if (flat[b] - flat[a]).cross(flat[c] - flat[a]) < 0:
            b, c = c, b
        faces.append((ids[a], ids[b], ids[c]))
    mesh = bpy.data.meshes.new("15 • Rounded housing" + (" Lite" if lite else ""))
    local = ob.matrix_world.inverted()
    mesh.from_pydata([local @ Vector(p) for p in points], [], faces)
    mesh.update()
    assert not mesh.validate(verbose=True)
    mesh.polygons.foreach_set("use_smooth", np.ones(len(faces), dtype=bool))
    mesh.normals_split_custom_set_from_vertices(normals)
    return mesh


def paint(ob, mat):
    mesh = ob.data
    assert mesh.users == 1 and not mesh.uv_layers
    mesh.materials.clear()
    mesh.materials.append(mat)
    layer = mesh.uv_layers.new(name="15 • Sand")
    world = np.array([ob.matrix_world @ v.co for v in mesh.vertices])
    corners = np.array([loop.vertex_index for loop in mesh.loops])
    axes = np.abs([ob.matrix_world.to_3x3() @ p.normal for p in mesh.polygons]).argmax(axis=1)
    uv = project(ob.name, world[corners], np.repeat(axes, [p.loop_total for p in mesh.polygons]))
    uv[:, 1] = 1 - uv[:, 1]
    layer.data.foreach_set("uv", uv.ravel())


def build_scene(out):
    bpy.ops.wm.open_mainfile(filepath=str(MODELS / "CSAW_14.blend"), use_scripts=False)
    scene = bpy.context.scene
    scene.frame_set(1)
    bpy.context.view_layer.update()
    shell = bpy.data.objects[SHELL]
    lite, full = housing(shell, True), housing(shell, False)
    old = shell.data
    shell.modifiers.clear()
    shell.data = full
    bpy.data.meshes.remove(old)
    mat = surface_material(out / "surface", FINISH, MAPS, "15", (0.24, 0.18, 0.12, 1), True)
    for parts in PARTS.values():
        for name in parts:
            paint(bpy.data.objects[name], mat)
    # The older ruby finish is shared with a different module.
    glass = bpy.data.materials[RUBY].copy()
    glass.name = GLASS
    for name in GLAZED:
        bpy.data.objects[name].data.materials[0] = glass
    for name, (rgb, metal, rough) in PALETTE.items():
        mat = bpy.data.materials[name]
        assert all(o.parent.name == MODULE for o in scene.objects if name in getattr(o.data, "materials", []))
        mat.diffuse_color = (*rgb, 1)
        mat.metallic, mat.roughness = metal, rough
        for node in mat.node_tree.nodes:
            if node.type == "BSDF_PRINCIPLED":
                node.inputs["Base Color"].default_value = (*rgb, 1)
                node.inputs["Metallic"].default_value = metal
                node.inputs["Roughness"].default_value = rough
            elif node.type == "MAP_RANGE":
                node.inputs[3].default_value = rough - 0.10
                node.inputs[4].default_value = rough + 0.10
    scene.name = "CSAW   /   15"
    bpy.data.objects["CSAW"]["purpose"] = "CSAW 15 · sand finish · exterior game art"
    note = bpy.data.texts["00 • 开始审阅"]
    previous = note.as_string()
    note.clear()
    note.write("CSAW　/　15　沙色外壳　·　待评审\n"
               "第 1 帧在材质预览中查看 10_PEQ box。观察外沿的高光、细砂纹、金属圈与深灰标签。\n"
               "打开项目根目录下的 viewer/peq.html 可对照两版。\n\n" + previous)
    for screen in bpy.data.screens:
        for area in screen.areas:
            if area.type == "VIEW_3D":
                view = area.spaces.active.region_3d
                view.view_location = Vector((-2.045, 0, 0.512))
                view.view_rotation = Vector((0.62, -1, -0.69)).to_track_quat("-Z", "Y")
                view.view_distance = 1.72
                view.view_perspective = "ORTHO"
    bpy.context.view_layer.objects.active = shell
    bpy.context.preferences.filepaths.save_version = 0
    bpy.ops.wm.save_as_mainfile(filepath=str(out / "CSAW_15.blend"), compress=True, relative_remap=False)
    return full, lite


def components(positions, faces):
    """Find separate pieces in a V14 material batch, welding only for identification."""
    points, ids = np.unique(positions, axis=0, return_inverse=True)
    triangles = ids.ravel()[faces]
    parent = np.arange(len(points))

    def root(i):
        while parent[i] != i:
            parent[i] = parent[parent[i]]
            i = parent[i]
        return i

    for i, j, k in triangles:
        parent[root(i)] = parent[root(j)] = root(k)
    return np.array([root(i) for i in triangles[:, 0]])


def new_shell(mesh, pivot):
    """Convert only the replacement housing into glTF's Y-up module coordinates."""
    world = bpy.data.objects[SHELL].matrix_world
    pos = np.array([world @ v.co for v in mesh.vertices])
    nor = np.array([v.vector for v in mesh.corner_normals])
    corners = np.array([loop.vertex_index for loop in mesh.loops])
    loops = np.array([tri.loops for tri in mesh.loop_triangles])
    return (pos[corners[loops]][:, :, [0, 2, 1]] * [1, 1, -1] - pivot,
            nor[loops][:, :, [0, 2, 1]] * [1, 1, -1])


def build_glb(out, suffix, shell):
    data, blocks = load_glb(MODELS / f"CSAW_14{suffix}.glb")
    views, accessors = data["bufferViews"], data["accessors"]
    pivot = next(n["translation"] for n in data["nodes"] if n["name"] == MODULE)
    mesh = next(m for m in data["meshes"] if m["name"] == MODULE)
    materials = data["materials"]

    def stream(index, component):
        acc = accessors[index]
        view = acc["bufferView"]
        assert acc["componentType"] == component and not acc.get("byteOffset") and "byteStride" not in views[view]
        return np.frombuffer(blocks[view], "<f4" if component == 5126 else "<u2").reshape(-1, 3)

    def update(index, values, bounds=False):
        acc = accessors[index]
        blocks[acc["bufferView"]] = values.tobytes()
        acc["count"] = len(values)
        if bounds:
            acc.update(min=values.min(axis=0).tolist(), max=values.max(axis=0).tolist())

    def add(values, kind, bounds=False):
        indices = kind == "SCALAR"
        accessors.append({"bufferView": len(views), "componentType": 5123 if indices else 5126, "type": kind})
        views.append({"buffer": 0, "target": 34963 if indices else 34962})
        blocks.append(None)
        update(-1, values, bounds)
        return len(accessors) - 1

    def world(points):
        return (points.astype(float) + pivot)[..., [0, 2, 1]] * [1, -1, 1]

    atlas = []
    for primitive in mesh["primitives"]:
        mat = materials[primitive["material"]]
        name = mat["name"]
        if name == RUBY:
            primitive["material"] = len(materials)
            mat = {"name": GLASS, "doubleSided": True}
            materials.append(mat)
            name = GLASS
        if name in PALETTE:
            rgb, metal, rough = PALETTE[name]
            mat["pbrMetallicRoughness"] = {"baseColorFactor": [*rgb, 1], "metallicFactor": metal,
                                           "roughnessFactor": rough}
        if name not in PARTS:
            continue
        attr = primitive["attributes"]
        assert set(attr) == {"POSITION", "NORMAL"}
        pos, nor = (stream(attr[key], 5126) for key in ("POSITION", "NORMAL"))
        faces = stream(primitive["indices"], 5123)
        group = components(pos, faces)
        centers = {}
        for key in np.unique(group):
            pts = world(pos[faces[group == key].ravel()])
            centers[key] = (pts.min(axis=0) + pts.max(axis=0)) / 2
        keep = np.ones(len(faces), dtype=bool)
        for part in PARTS[name]:
            ob = bpy.data.objects[part]
            mid = ob.matrix_world @ Vector(np.mean(ob.bound_box, axis=0))
            key, = [k for k, c in centers.items() if np.linalg.norm(c - mid) < 0.003]
            del centers[key]
            keep[group == key] = False
            idx = faces[group == key]
            vertices, normals = new_shell(shell, pivot) if part == SHELL else (pos[idx], nor[idx])
            xyz = world(vertices)
            a, b, c = xyz.transpose(1, 0, 2)
            axes = np.abs(np.cross(b - a, c - a)).argmax(axis=1)
            uv = project(part, xyz.reshape(-1, 3), axes.repeat(3))
            atlas.append(np.column_stack((vertices.reshape(-1, 3), normals.reshape(-1, 3), uv)))
        # Compact the unmodified triangles without re-simplifying either V14 LOD.
        used, remap = np.unique(faces[keep].ravel(), return_inverse=True)
        update(attr["POSITION"], pos[used], True)
        update(attr["NORMAL"], nor[used])
        update(primitive["indices"], remap.astype("<u2"))

    assert len(atlas) == 8
    values, idx = np.unique(np.vstack(atlas).astype("<f4"), axis=0, return_inverse=True)
    pos, nor, uv = np.split(values, (3, 6), axis=1)
    ids, tangents, indices = split_tangents(pos, nor, idx.reshape(-1, 3), uv)
    assert np.array_equal(ids[indices], idx.ravel())
    attrs = {"POSITION": add(pos[ids], "VEC3", True), "NORMAL": add(nor[ids], "VEC3"),
             "TEXCOORD_0": add(uv[ids], "VEC2"), "TANGENT": add(tangents, "VEC4")}
    mesh["primitives"].append({"material": len(materials), "attributes": attrs, "indices": add(indices, "SCALAR")})
    tex = len(data["textures"])
    for name in MAPS:
        data["textures"].append({"source": len(data["images"])})
        data["images"].append({"name": name, "mimeType": "image/png", "bufferView": len(views)})
        views.append({"buffer": 0})
        blocks.append((out / "surface" / (name + ".png")).read_bytes())
    materials.append({
        "name": FINISH, "doubleSided": True, "normalTexture": {"index": tex + 2},
        "pbrMetallicRoughness": {"baseColorTexture": {"index": tex},
                                 "metallicRoughnessTexture": {"index": tex + 1}},
    })
    root = next(n for n in data["nodes"] if n["name"] == "CSAW")
    root["extras"]["purpose"] = bpy.data.objects["CSAW"]["purpose"]
    data["asset"]["generator"] += " + CSAW peq15"
    save_glb(out / f"CSAW_15{suffix}.glb", data, blocks)


if __name__ == "__main__":
    if not bpy.app.background:
        raise RuntimeError("Use background Blender to keep your open document unchanged.")
    renders = ROOT / "renders"
    renders.mkdir(exist_ok=True)
    output = Path(tempfile.mkdtemp(prefix="peq15-", dir=renders))
    (output / "surface").mkdir()
    make_maps(output / "surface")
    for suffix, shell in zip(("", "_Lite"), build_scene(output)):
        build_glb(output, suffix, shell)
    print("Rebuilt artwork", output)
