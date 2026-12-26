"""Refresh the legacy edge strips with problematic geometry in the full or Lite exports."""
import bmesh
import bpy
import numpy as np

import controls20
import front19
from artwork import batch, evaluated_corners
from grip14 import project as stipple
from sand15 import project as sand

# Only the older finishes with reversed or collapsed corners in one of the two LODs.
LEGACY = {2: {3, 4}, 3: {3, 25}, 5: {6, 7, 14, 25, 26, 27}, 6: {3, 4, 5, 22, 25},
          7: {3, 4, 5, 6, 7, 22, 28, 42, 43, 46}, 10: {2, 3, 5, 9, 10, 11, 15, 20, 22}}


def legacy_parts(groups):
    result = {}
    for i, ids in LEGACY.items():
        objects = sorted(groups[i].children_recursive, key=lambda o: o.name)
        for ob in objects:
            if ob.type not in ("MESH", "CURVE", "FONT") or len(ob.data.materials) != 1:
                continue
            name = ob.data.materials[0].name
            if int(name[:2]) not in ids or name in {"15 • Screen ink", PRINT}:
                continue
            if ob.type == "MESH" and ob.data.uv_layers and i not in (5, 10):
                continue
            zone = ""
            if i == 7:
                zone = "neck" if ob.name.startswith("Neck") else "swing" if ob.name.startswith("Swing") else "sleeve"
                if (zone, int(name[:2])) in {("neck", 43), ("swing", 22)}:
                    continue
            result.setdefault((i, name, zone), []).append(ob)
    return result


def bevel_fix(ob):
    if ob.type != "MESH" or not ob.modifiers:
        return
    mods = ob.modifiers
    assert [m.type for m in mods] == ["BEVEL", "WEIGHTED_NORMAL"], ob.name
    bevel, normals = mods
    heel = ob.name == "CTR • inlaid heel seam"
    rim = ob.name == "Swing • sculpted long cheek"
    if heel or rim:
        # Follow the convex outer arcs without pinching the inside of the rubber seam.
        mesh = ob.data
        bm = bmesh.new()
        try:
            bm.from_mesh(mesh)
            mask = np.array([e.calc_face_angle_signed() > (0.68 if heel else 0.53)
                             and (not heel or e.calc_length() > 0.05) for e in bm.edges], np.float32)
        finally:
            bm.free()
        attr = mesh.attributes.new("bevel_weight_edge", "FLOAT", "EDGE")
        attr.data.foreach_set("value", mask)
        bevel.limit_method = "WEIGHT"
    if heel:
        bevel.width = 0.00108
        bevel.loop_slide = False
        bevel.harden_normals = True
        normals.keep_sharp = True
        return
    if ob.name == "Lower • panel reveal":
        bevel.width = 0.00145
    elif ob.name == "PEQ • window":
        bevel.width = 0.00144
    elif ob.name == "PEQ • grommet core":
        bevel.width = 0.00315
    elif ob.name.startswith(("Socket head", "Slotted screw")):
        bevel.width = min(bevel.width, 0.00082)
    clean = mods.new("26 • Dissolve diagonals", "DECIMATE")
    clean.decimate_type = "DISSOLVE"
    clean.angle_limit = 0.015
    clean.delimit = {"NORMAL", "UV"}
    mods.move(2, 0)
    bevel.loop_slide = False
    bevel.harden_normals = True
    bevel.angle_limit = 1.33 if ob.name == "Grip • sculpted shell" else 0.72
    normals.keep_sharp = True
    tri = mods.new("26 • Triangle order", "TRIANGULATE")
    tri.quad_method = tri.ngon_method = "BEAUTY"
    tri.keep_custom_normals = True


# Keep the rounded lip of the pad and the highlight around the handle openings
# in the light mesh. Only these existing material batches need a new export.
LITE = {
    11: {"20 • Handle / charcoal wings", "20 • Handle / smoked bridge"},
    16: {"19 • Remote / formed rim", "19 • Remote / dark case", "19 • Remote / satin trim",
         "05 • Recess", "02 • Smoked aluminium"},
    17: {"19 • Pad / soft field", "19 • Pad / raised rubber"},
}
SOFT_EDGES = {"swept wing", "bridge", "shoulder", "base", "clamp", "light socket",
              "rubber well", "collar", "center pad", "ribbed rubber"}
RINGS = ("CTR • cap shading", "CTR • flush cap", "CTR • screw surround",
         "CTR • socket shade", "CTR • satin inner lip")


def retain_edges(groups):
    """Keep V19/V20's Lite outline simplification and round the visible edges."""
    result = {(i, name, ""): [] for i, names in LITE.items() for name in sorted(names)}
    for i, names in LITE.items():
        artist = controls20 if i == 11 else front19
        others = []
        for ob in sorted(groups[i].children, key=lambda o: o.name):
            name = ob.data.materials[0].name
            if name not in names:
                continue
            result[i, name, ""].append(ob)
            part = artist.piece(ob)
            if part not in SOFT_EDGES:
                others.append(ob)
                continue
            bevel, = [m for m in ob.modifiers if m.type == "BEVEL"]
            if part == "shoulder":
                bevel.segments = 2
            clean, = [m for m in ob.modifiers if m.type == "DECIMATE"]
            clean.delimit = {"NORMAL", "UV"}
            clean.angle_limit = {"swept wing": 0.14, "shoulder": 0.18, "bridge": 0.39,
                                 "light socket": 0.18, "ribbed rubber": 0.28}.get(part, 0.34)
        artist.lite_segments(others)
    assert all(result.values())
    return result


def simplify(ob):
    if ob.type == "CURVE":
        ob.data.resolution_u = 4
        ob.data.bevel_resolution = 1
        return
    for md in ob.modifiers:
        if md.type == "BEVEL":
            md.segments = 1
        elif md.type == "DECIMATE" and ob.name.startswith(RINGS):
            # Collapse near-coplanar steps on the small stock rings only.
            md.angle_limit = 0.092


def process(parts, edit):
    for pieces in parts.values():
        for ob in pieces:
            edit(ob)
    bpy.context.view_layer.update()


def sample(ob, pivot, dg):
    if ob.type != "MESH" or not ob.data.uv_layers:
        return evaluated_corners(ob, pivot, dg)
    uv = ob.data.uv_layers.active.name
    if uv == front19.UV:
        return front19.corners(ob, pivot, dg)
    if uv == controls20.UV:
        return controls20.corners(ob, pivot, dg)

    # Reproject bevels with the original V14 and V15 mappings. Blender's UV interpolation
    # can vary by one float unit, enough to change a tangent on the narrow return edges.
    def project(obj, xyz, coords):
        if uv == "14 • Grip":
            return np.column_stack(stipple(xyz[:, 0], xyz[:, 2], xyz[:, 1]))
        assert uv == "15 • Sand"
        # The housing and nose have three disjoint islands. The other six fittings
        # have a single oblique projection, independent of the selected axis.
        v = coords[:, 1] * 1024
        axes = np.where(v > 784, 0, np.where(v > 528, 1, 2))
        return sand(obj.name, xyz, axes)

    return evaluated_corners(ob, pivot, dg, uv, project)


def clean_type(data, blocks, p):
    """Drop collapsed glyph triangles only. Keep every other stroke in its original order."""
    attr = p["attributes"]
    assert set(attr) == {"POSITION", "NORMAL"}

    def read(key, fmt):
        acc = data["accessors"][key]
        return np.frombuffer(blocks[acc["bufferView"]], fmt).reshape(-1, 3)

    pos = read(attr["POSITION"], "<f4")
    normal = read(attr["NORMAL"], "<f4")
    faces = read(p["indices"], "<u2")
    a, b, c = pos[faces].astype(float).transpose(1, 0, 2)
    keep = np.any(np.cross(b - a, c - a) != 0, axis=1)
    assert np.count_nonzero(~keep) == 6
    used, indices = np.unique(faces[keep], return_inverse=True)
    return pos[used], normal[used], None, None, indices.ravel().astype("<u2")


def rewrite(data, blocks, p, arrays):
    """Reuse all accessors. Each stock zone moves rigidly, including new bevel corners."""
    pos, normal, uv, tangent, index = arrays
    updates = {"POSITION": pos, "NORMAL": normal}
    if uv is not None:
        updates.update(TEXCOORD_0=uv, TANGENT=tangent)
    assert updates.keys() == p["attributes"].keys()

    def update(key, values, component):
        acc = data["accessors"][key]
        view = acc["bufferView"]
        assert acc["componentType"] == component
        assert not acc.get("byteOffset") and "byteStride" not in data["bufferViews"][view]
        acc["count"] = len(values)
        blocks[view] = values.tobytes()
        if "min" in acc or key == p["attributes"]["POSITION"]:
            acc.update(min=np.atleast_1d(values.min(axis=0)).tolist(), max=np.atleast_1d(values.max(axis=0)).tolist())

    if "targets" in p:
        target, = p["targets"]
        key = target["POSITION"]
        acc = data["accessors"][key]
        assert target.keys() == {"POSITION"} and acc["min"] == acc["max"]
        delta = np.array(acc["min"], "<f4")
        assert blocks[acc["bufferView"]] == delta.tobytes() * acc["count"]
        update(key, np.tile(delta, (len(pos), 1)), 5126)
    for name, values in updates.items():
        update(p["attributes"][name], values, 5126)
    update(p["indices"], index, 5123)


TEXT = {(6, "16 • Etch"), (10, "15 • Screen ink")}
PRINT = "26 • Grip / charcoal print"
INK = (0.009, 0.011, 0.013, 1)


def lettering(grip):
    """Keep the two font objects editable, following the two molded panels in either LOD."""
    mat = bpy.data.materials.new(PRINT)
    mat.diffuse_color = INK
    shader = next(n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
    shader.inputs["Base Color"].default_value = INK
    shader.inputs["Metallic"].default_value = 0.09
    shader.inputs["Roughness"].default_value = 0.485
    seats = [o for o in grip.children if o.name.startswith("Grip • upper island")]
    labels = sorted((o for o in grip.children if o.type == "FONT"), key=lambda ob: ob.name)
    assert len(labels) == len(seats) == 2
    for ob in labels:
        ob.data.materials[0] = mat
        follow = ob.modifiers.new("26 • Follow the molded panel", "SHRINKWRAP")
        follow.target, = [seat for seat in seats if seat.matrix_world.translation.y * ob.matrix_world.translation.y > 0]
        follow.wrap_method = "PROJECT"
        follow.use_project_z = True
        follow.use_positive_direction = False
        follow.use_negative_direction = True
        follow.offset = 0.00032
    bpy.context.view_layer.update()
    return labels


def legacy_streams(data, blocks, parts, labels):
    dg = bpy.context.evaluated_depsgraph_get()
    pivots = {n["name"]: n.get("translation") for n in data["nodes"]}
    seen, type_seen = set(), set()
    for mesh in data["meshes"]:
        i = int(mesh["name"][:2])
        if i not in LEGACY and i not in LITE:
            continue
        for p in mesh["primitives"]:
            name = data["materials"][p["material"]]["name"]
            zone = p["extras"]["artZone"] if i == 7 else ""
            key = i, name, zone
            if key in parts:
                assert key not in seen
                seen.add(key)
                arrays = batch(parts[key], pivots[mesh["name"]], dg, sample)
            elif i == 5 and name == "04 • Parkerized steel":
                arrays = batch(labels, pivots[mesh["name"]], dg, sample)
                assert len(arrays[-1]) == 410 * 3
                p["material"] = len(data["materials"])
                data["materials"].append({"name": PRINT, "doubleSided": True, "pbrMetallicRoughness": {
                    "baseColorFactor": list(INK), "metallicFactor": 0.09, "roughnessFactor": 0.485}})
            elif (i, name) in TEXT:
                type_seen.add((i, name))
                arrays = clean_type(data, blocks, p)
            else:
                continue
            rewrite(data, blocks, p, arrays)
    assert seen == parts.keys() and type_seen == TEXT
