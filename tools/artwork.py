"""Shared I/O for the existing CSAW artwork packages. Run in Blender."""
import json
import struct
import zlib

import bpy
import numpy as np
from mathutils import Vector


def write_png(path, pixels):
    def chunk(tag, data):
        return struct.pack(">I", len(data)) + tag + data + struct.pack(">I", zlib.crc32(tag + data))

    header = struct.pack(">IIBBBBB", pixels.shape[1], pixels.shape[0], 8, 2, 0, 0, 0)
    rgb = np.clip(np.rint(pixels), 0, 255).astype(np.uint8)
    rows = b"".join(b"\0" + row.tobytes() for row in rgb)
    path.write_bytes(b"\x89PNG\r\n\x1a\n" + chunk(b"IHDR", header)
                     + chunk(b"IDAT", zlib.compress(rows, 9)) + chunk(b"IEND", b""))


def surface_material(folder, name, maps, version, preview, metallic_map=False):
    mat = bpy.data.materials.new(name)
    if bpy.app.version < (5, 0, 0):
        mat.use_nodes = True
    mat.diffuse_color = preview
    mat.roughness = 0.63
    tree = mat.node_tree
    shader = next(n for n in tree.nodes if n.type == "BSDF_PRINCIPLED")
    shader.location = (0, 330)
    shader.inputs["Metallic"].default_value = 0
    uv = tree.nodes.new("ShaderNodeTexCoord")
    uv.location = (-1020, 100)
    textures = []
    for name, level in zip(maps, [500, 130, -240]):
        image = bpy.data.images.load(str(folder / (name + ".png")))
        image.name = version + " / " + name
        image.colorspace_settings.name = "sRGB" if name == maps[0] else "Non-Color"
        image.pack()
        image.filepath = "//surface/" + name + ".png"
        # Blender keeps a separate unpack destination alongside the image path.
        image.packed_files[0].filepath = image.filepath
        node = tree.nodes.new("ShaderNodeTexImage")
        node.location = (-770, level)
        node.image = image
        node.label = name
        tree.links.new(uv.outputs["UV"], node.inputs["Vector"])
        textures.append(node.outputs["Color"])
    split = tree.nodes.new("ShaderNodeSeparateColor")
    split.location = (-365, 90)
    normal = tree.nodes.new("ShaderNodeNormalMap")
    normal.location = (-365, -220)
    tree.links.new(textures[0], shader.inputs["Base Color"])
    tree.links.new(textures[1], split.inputs[0])
    tree.links.new(split.outputs[1], shader.inputs["Roughness"])
    if metallic_map:
        tree.links.new(split.outputs[2], shader.inputs["Metallic"])
    tree.links.new(textures[2], normal.inputs["Color"])
    tree.links.new(normal.outputs["Normal"], shader.inputs["Normal"])
    return mat


def split_tangents(positions, normals, faces, uv):
    """Run Blender's MikkTSpace on the original triangles, including the Lite mesh."""
    mesh = bpy.data.meshes.new("Artwork tangents")
    try:
        mesh.from_pydata(positions.tolist(), [], faces.tolist())
        mesh.update()
        mesh.polygons.foreach_set("use_smooth", np.ones(len(faces), dtype=bool))
        mesh.normals_split_custom_set_from_vertices(normals.tolist())
        layer = mesh.uv_layers.new()
        coords = uv[faces.ravel()].copy()
        coords[:, 1] = 1 - coords[:, 1]
        layer.data.foreach_set("uv", coords.ravel())
        mesh.calc_tangents(uvmap=layer.name)
        # The V13 format has one index per vertex. Split a vertex where adjacent
        # corners need different tangent frames, keeping every triangle in order.
        vertices = {}
        indices = []
        for loop in mesh.loops:
            i = loop.vertex_index
            n = Vector(normals[i]).normalized()
            t = loop.tangent
            t = t - n * t.dot(n)
            if t.length < 1e-6:
                t = n.orthogonal()
            key = (i, *t.normalized(), loop.bitangent_sign)
            indices.append(vertices.setdefault(key, len(vertices)))
        assert len(vertices) < 65535
        values = np.array(list(vertices), dtype="<f4")
        return values[:, 0].astype(int), values[:, 1:], np.array(indices, dtype="<u2")
    finally:
        bpy.data.meshes.remove(mesh)


def load_glb(path):
    raw = path.read_bytes()
    size = struct.unpack_from("<I", raw, 12)[0]
    data = json.loads(raw[20:20 + size])
    body = memoryview(raw)[28 + size:]
    views = data["bufferViews"]
    blocks = [body[v.get("byteOffset", 0):v.get("byteOffset", 0) + v["byteLength"]] for v in views]
    assert len(data["buffers"]) == 1
    return data, blocks


def save_glb(path, data, blocks):
    views = data["bufferViews"]
    payload = bytearray()
    for view, block in zip(views, blocks, strict=True):
        payload.extend(b"\0" * (-len(payload) % 4))
        view.update(byteOffset=len(payload), byteLength=len(block))
        payload.extend(block)
    data["buffers"][0]["byteLength"] = len(payload)
    payload.extend(b"\0" * (-len(payload) % 4))
    meta = json.dumps(data, ensure_ascii=False, separators=(",", ":")).encode()
    meta += b" " * (-len(meta) % 4)
    with path.open("wb") as f:
        f.write(struct.pack("<4sIII4s", b"glTF", 2, len(meta) + len(payload) + 28, len(meta), b"JSON"))
        f.write(meta)
        f.write(struct.pack("<I4s", len(payload), b"BIN\0"))
        f.write(payload)


def paint_mesh(ob, uv_name, project):
    mesh = ob.data
    assert mesh.users == 1 and not mesh.uv_layers
    layer = mesh.uv_layers.new(name=uv_name)
    pos = np.array([ob.matrix_world @ v.co for v in mesh.vertices])
    ids = np.array([loop.vertex_index for loop in mesh.loops])
    normals = np.array([ob.matrix_world.to_3x3() @ p.normal for p in mesh.polygons])
    uv = project(ob, pos[ids], np.repeat(normals, [p.loop_total for p in mesh.polygons], axis=0))
    uv[:, 1] = 1 - uv[:, 1]
    layer.data.foreach_set("uv", uv.ravel())
    mesh.update()


def evaluated_corners(ob, pivot, depsgraph, uv_name=None, export_uv=None):
    """Return evaluated triangles with split normals, in glTF node space."""
    ev = ob.evaluated_get(depsgraph)
    if ob.type == "MESH":
        return mesh_corners(ob, ev.data, ev.matrix_world, pivot, uv_name, export_uv)
    try:
        return mesh_corners(ob, ev.to_mesh(), ev.matrix_world, pivot, uv_name, export_uv)
    finally:
        ev.to_mesh_clear()


def mesh_corners(ob, mesh, world, pivot, uv_name, export_uv):
    mat = np.array(world, dtype=float)
    linear = mat[:3, :3]
    assert np.linalg.det(linear) > 0
    pos = np.array([v.co for v in mesh.vertices], float) @ linear.T + mat[:3, 3]
    nor = np.array([v.vector for v in mesh.corner_normals], float) @ np.linalg.inv(linear)
    nor /= np.linalg.norm(nor, axis=1, keepdims=True)
    nor = nor[:, [0, 2, 1]] * [1, 1, -1]
    verts = [loop.vertex_index for loop in mesh.loops]
    loops = np.array([tri.loops for tri in mesh.loop_triangles]).ravel()
    xyz = pos[:, [0, 2, 1]] * [1, 1, -1] - pivot
    columns = [xyz[verts], nor]
    if uv_name:
        uv = np.array([item.uv for item in mesh.uv_layers[uv_name].data], float)
        uv[:, 1] = 1 - uv[:, 1]
        columns.append(export_uv(ob, pos[verts], uv))
    return np.column_stack(columns)[loops].astype("<f4")


def batch(parts, pivot, depsgraph, corners):
    data = np.vstack([corners(ob, pivot, depsgraph) for ob in parts])
    assert np.isfinite(data).all()
    unique, indices = np.unique(data, axis=0, return_inverse=True)
    pos, nor, uv = np.split(unique, (3, 6), axis=1)
    if not uv.shape[1]:
        assert len(unique) < 65535
        return pos, nor, None, None, indices.ravel().astype("<u2")
    ids, tangents, idx = split_tangents(pos, nor, indices.reshape(-1, 3), uv)
    assert np.array_equal(ids[idx], indices.ravel())
    return pos[ids], nor[ids], uv[ids], tangents, idx


def embed_maps(data, blocks, folder, names):
    views = data["bufferViews"]
    tex = len(data["textures"])
    for name in names:
        data["textures"].append({"source": len(data["images"])})
        data["images"].append({"name": name, "mimeType": "image/png", "bufferView": len(views)})
        views.append({"buffer": 0})
        blocks.append((folder / (name + ".png")).read_bytes())
    return tex


def replace_streams(data, blocks, primitive, arrays):
    """Keep existing accessor indices and append UVs and tangents when present."""
    pos, nor, uv, tangents, idx = arrays
    views, accessors = data["bufferViews"], data["accessors"]
    attr = primitive["attributes"]
    assert set(attr) == {"POSITION", "NORMAL"}
    for key, values in [(attr["POSITION"], pos), (attr["NORMAL"], nor), (primitive["indices"], idx)]:
        acc = accessors[key]
        assert not acc.get("byteOffset") and "byteStride" not in views[acc["bufferView"]]
        assert acc["componentType"] == (5123 if key == primitive["indices"] else 5126)
        acc["count"] = len(values)
        blocks[acc["bufferView"]] = values.tobytes()
    accessors[attr["POSITION"]].update(min=pos.min(axis=0).tolist(), max=pos.max(axis=0).tolist())
    if uv is None:
        assert tangents is None
        return
    for key, values in [("TEXCOORD_0", uv), ("TANGENT", tangents)]:
        attr[key] = len(accessors)
        accessors.append({"bufferView": len(views), "componentType": 5126,
                          "type": f"VEC{values.shape[1]}", "count": len(values)})
        views.append({"buffer": 0, "target": 34962})
        blocks.append(values.tobytes())
