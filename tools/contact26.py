"""Bake restrained local shading on the editable cages and carry it through both glTF LODs."""
from collections import defaultdict

import bpy
import numpy as np
from mathutils import Vector
from mathutils.bvhtree import BVHTree

ATTRIBUTE = "26 • Contact"
CLEAR = {"18 • R4 / coated glass", "20 • Optical glass", "23 • Reflex point", "26 • Status / red glass"}
# Short reach for small levers, longer for the stock, handguard and grips. No light direction is baked.
REACH = (0, .047, .066, .063, .076, .086, .071, .087, .042, .061, .052, .041,
         .024, .028, .047, .068, .028, .019, 0, .024, .027, .012, .03)


def field(collection, prop, cols, dtype=np.float32):
    data = np.empty((len(collection), cols), dtype=dtype)
    collection.foreach_get(prop, data.ravel())
    return data


def coords(mesh, transform):
    return field(mesh.vertices, "co", 3) @ transform[:3, :3].T + transform[:3, 3]


def shell(parts, dg):
    points, triangles, count = [], [], 0
    for ob in parts:
        ev = ob.evaluated_get(dg)
        points.append(coords(ev.data, np.asarray(ev.matrix_world)))
        triangles.append(count + field(ev.data.loop_triangles, "vertices", 3, np.int32))
        count += len(points[-1])
    return BVHTree.FromPolygons(np.vstack(points).tolist(), np.vstack(triangles).tolist(), all_triangles=True)


def directions(count):
    sphere = []
    for i in range(count):
        z = 2 * (i + 0.5) / count - 1
        r = np.sqrt(1 - z * z)
        angle = np.pi * (3 - np.sqrt(5)) * i
        sphere.append(Vector((r * np.cos(angle), r * np.sin(angle), z)))
    return sphere


def shadow(position, normal, bvh, reach, rays):
    n = Vector(normal)
    start = Vector(position) + n * (reach * 0.009)
    total, covered = 0, 0
    for ray in rays:
        weight = n.dot(ray)
        if weight <= 0:
            continue
        total += weight
        dist = bvh.ray_cast(start, ray, reach)[3]
        if dist is not None:
            covered += weight * (1 - dist / reach) ** 2
    return covered / max(total, 1e-6)


def paint_contacts(ob, bvh, reach, rays):
    mesh = ob.data
    assert not mesh.color_attributes and mesh.users == 1
    transform = np.asarray(ob.matrix_world)
    pts = coords(mesh, transform)
    normals = field(mesh.vertices, "normal", 3) @ np.linalg.inv(transform[:3, :3])
    normals /= np.maximum(1e-9, np.linalg.norm(normals, axis=1, keepdims=True))
    shade = np.array([shadow(p, n, bvh, reach, rays) for p, n in zip(pts, normals, strict=True)])

    # Smooth ray sampling over the one-ring without spreading a dark spot along long, thin faces.
    edges = field(mesh.edges, "vertices", 2, np.int32)
    a, b = np.vstack((edges, edges[:, ::-1])).T
    chord = pts[b] - pts[a]
    length = np.maximum(1e-9, np.linalg.norm(chord, axis=1))
    weight = 1 / (1 + (length / reach) ** 2)
    total = np.bincount(a, weight, minlength=len(pts))
    shade = (shade * 3 + np.bincount(a, shade[b] * weight, minlength=len(pts))) / (total + 3)
    bend = -np.sum(normals[a] * chord, axis=1) / length
    curve = np.bincount(a, bend, minlength=len(pts)) / np.maximum(1, np.bincount(a, minlength=len(pts)))
    rub = np.clip(curve * 2.2, -0.9, 1)
    tone = np.clip(0.927 + 0.079 * rub - 0.43 * shade, 0.57, 1)
    color = np.ones((len(pts), 4), np.float32)
    color[:, :3] = np.clip(tone[:, None] + shade[:, None] * (-0.012, -0.004, 0.012), 0, 1)
    layer = mesh.color_attributes.new(name=ATTRIBUTE, type="FLOAT_COLOR", domain="POINT")
    layer.data.foreach_set("color", color.ravel())
    mesh.update()


def connect(mat):
    tree = mat.node_tree
    shader = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
    dest = shader.inputs["Base Color"]
    # Cycles can report alpha = 1 for missing attributes on a font or curve. Test the
    # intensity instead. Zero is reserved for these unpainted surfaces.
    attr = tree.nodes.new("ShaderNodeAttribute")
    attr.attribute_name = ATTRIBUTE
    attr.location = (shader.location.x - 438, shader.location.y + 491)
    mix = tree.nodes.new("ShaderNodeMixRGB")
    mix.blend_type = "MULTIPLY"
    mix.label = ATTRIBUTE
    mix.location = (shader.location.x - 195, shader.location.y + 326)
    mix.inputs[1].default_value = dest.default_value
    if dest.is_linked:
        tree.links.new(dest.links[0].from_socket, mix.inputs[1])
    tree.links.new(attr.outputs["Color"], mix.inputs[2])
    present = tree.nodes.new("ShaderNodeMath")
    present.operation = "GREATER_THAN"
    present.inputs[1].default_value = 0.25
    present.location = (shader.location.x - 423, shader.location.y + 267)
    tree.links.new(attr.outputs["Fac"], present.inputs[0])
    tree.links.new(present.outputs[0], mix.inputs[0])
    tree.links.new(mix.outputs[0], dest)


def bake(groups, frames):
    scene = bpy.context.scene
    dg = bpy.context.evaluated_depsgraph_get()
    rays = directions(48)
    materials = {}
    for i, group in sorted(groups.items()):
        scene.frame_set(frames.get(i, 1))
        moving = defaultdict(list)
        for ob in sorted(group.children_recursive, key=lambda o: o.name):
            if ob.type != "MESH" or any(m.name in CLEAR for m in ob.data.materials):
                continue
            # The sliding part of the stock has its own animated parent.
            moving[ob.parent.name].append(ob)
        for parts in moving.values():
            bvh = shell(parts, dg)
            for ob in parts:
                paint_contacts(ob, bvh, REACH[i], rays)
                materials.update({m.name: m for m in ob.data.materials})
    for mat in materials.values():
        connect(mat)
    scene.frame_set(1)


def collect(group, dg):
    """Keep the material boundaries during transfer, even on the moving stock."""
    result = defaultdict(list)
    inverse = np.linalg.inv(np.asarray(group.matrix_world))
    for ob in sorted(group.children_recursive, key=lambda o: o.name):
        if ob.type not in {"CURVE", "FONT", "MESH"}:
            continue
        ev = ob.evaluated_get(dg)
        mesh = ev.data if ob.type == "MESH" else ev.to_mesh()
        try:
            mat = np.asarray(ev.matrix_local) if ev.parent == group.evaluated_get(dg) else (
                inverse @ np.asarray(ev.matrix_world))
            gltf = (coords(mesh, mat)[:, [0, 2, 1]] * (1, 1, -1)).astype("<f4")
            layer = mesh.color_attributes.get(ATTRIBUTE)
            color = field(layer.data, "color", 4) if layer else np.ones((len(gltf), 4), np.float32)
            tris = field(mesh.loop_triangles, "vertices", 3, np.int32)
            slots = field(mesh.loop_triangles, "material_index", 1, np.int32).ravel()
            for slot in np.unique(slots):
                name = mesh.materials[slot].name
                if name == "19 • Lead / continuous UV":
                    name = "19 • Lead / smooth jacket"
                if name not in CLEAR:
                    result[name].append((gltf, tris[slots == slot], color))
        finally:
            if ob.type != "MESH":
                ev.to_mesh_clear()
    return result


def project(pieces, pos):
    """Interpolate on the nearest source triangle. Lite vertices can lie between source samples."""
    offsets = np.cumsum([0] + [len(pts) for pts, _, _ in pieces[:-1]])
    points = np.vstack([pts for pts, _, _ in pieces])
    faces = np.vstack([f + offset for offset, (_, f, _) in zip(offsets, pieces, strict=True)])
    colors = np.vstack([c for _, _, c in pieces])
    surface = BVHTree.FromPolygons(points.tolist(), faces.tolist(), all_triangles=True)
    nearest = [surface.find_nearest(p) for p in pos.tolist()]
    distance = np.array([d for _, _, _, d in nearest])
    p = np.array([list(hit) for hit, _, _, _ in nearest])
    ids = faces[[index for _, _, index, _ in nearest]]
    a, b, c = points[ids].astype(np.float64).transpose(1, 0, 2)
    normal = np.cross(b - a, c - a)
    length = np.maximum(1e-36, (normal * normal).sum(axis=1))
    v = (np.cross(p - a, c - a) * normal).sum(axis=1) / length
    w = (np.cross(b - a, p - a) * normal).sum(axis=1) / length
    factors = np.clip(np.column_stack((1 - v - w, v, w)), 0, 1)
    factors /= factors.sum(axis=1, keepdims=True)
    values = (colors[ids] * factors[:, :, None]).sum(axis=1)
    assert np.isfinite(values).all() and np.allclose(values[:, 3], 1)
    return np.rint(255 * np.clip(values, 0, 1)).astype("u1"), distance


def export_colors(data, blocks, groups, frames):
    dg = bpy.context.evaluated_depsgraph_get()
    for mesh in data["meshes"]:
        i = int(mesh["name"][:2])
        bpy.context.scene.frame_set(frames.get(i, 1))
        pieces = collect(groups[i], dg)
        for p in mesh["primitives"]:
            name = data["materials"][p["material"]]["name"]
            if name in CLEAR:
                continue
            source = pieces[name]
            assert source, (mesh["name"], name)
            if all(np.all(c == 1) for _, _, c in source):
                continue
            attr = p["attributes"]
            acc = data["accessors"][attr["POSITION"]]
            pos = np.frombuffer(blocks[acc["bufferView"]], "<f4").reshape(acc["count"], 3)
            colors, distance = project(source, pos)
            assert distance.max() < 0.004, (mesh["name"], name, distance.max())
            attr["COLOR_0"] = len(data["accessors"])
            data["accessors"].append({"bufferView": len(blocks), "type": "VEC4", "count": len(colors),
                                      "componentType": 5121, "normalized": True})
            data["bufferViews"].append({"buffer": 0, "target": 34962})
            blocks.append(colors.tobytes())
    bpy.context.scene.frame_set(1)
