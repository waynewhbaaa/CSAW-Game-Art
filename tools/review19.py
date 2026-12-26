"""Compare the V19 artwork with V18, reimport both glTF variants and optionally render the review set."""
import json
import math
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix
from mathutils.bvhtree import BVHTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from artwork import load_glb
from check import verify_model
from finish19 import GRIP, LEAD, PAD, SIZE, WIRE, WIRE_TILE, charts
from front19 import (CABLE, INK, LABEL, LOOKS, MODELS, PLAIN, UV, corners, lite_segments,
                     objects, plain_corners)
from review14 import check_images, render, snapshot
from review16 import check_piece, read_batch, reimport, zero_area
from review17 import check_compact, profile_offsets

BASE = MODELS / "CSAW_18.blend"
STATUS = "18_PEQ status"
CLOSE = [
    ("brace", (-1.712, 0, -0.461), (0.35, 1, -0.26), 1.57, 1848, 1056),
    ("tread", (-1.649, 0, -0.574), (-0.53, 0.57, -1), 0.794, 1600, 1200),
    ("lead", (-1.028, -0.051, 0.452), (-0.27, -0.80, 1), 1.176, 1848, 1056),
    ("pad", (-0.913, -0.008, 0.412), (0.40, 0.81, 1.10), 0.592, 1600, 1200),
]
BACK = [
    ("brace-back", (-1.70, 0, -0.467), (-0.48, -1, 0.18), 1.568, 1848, 1056),
    ("tread-back", (-2.128, 0, -0.345), (-0.525, -0.70, -0.82), 0.641, 1600, 1200),
    ("lead-back", (-1.018, -0.051, 0.452), (0.14, 0.30, 1), 1.159, 1848, 1056),
    ("pad-back", (-0.934, -0.021, 0.429), (0.49, -1, 0.74), 0.649, 1600, 1200),
]
POSE = [
    (260, ("brace-pose", (-1.694, 0, -0.305), (-0.41, -1, -0.325), 1.964, 1848, 1056)),
    (525, ("tread-pose", (-1.851, 0, -0.443), (0.49, 0.48, -1), 1.263, 1600, 1200)),
    (49, ("lead-pose", (-1.111, -0.02, 0.415), (-0.32, -0.78, 1.63), 1.654, 1848, 1056)),
    (49, ("pad-pose", (-0.921, 0.004, 0.411), (0.26, 1, 0.636), 0.668, 1600, 1200)),
]
OVERVIEW = ("overview", (0, 0, -0.415), (0.33, 1, 0.24), 8.82, 2304, 1024)


def isolated(out, version, views, imported=False):
    scene = bpy.context.scene
    visible = [o for o in scene.objects if o.type in {"MESH", "FONT", "CURVE"} and not o.hide_render]
    try:
        for groups, subset in [({GRIP}, views[:2]), ({LEAD, PAD, STATUS}, views[2:])]:
            for ob in visible:
                ob.hide_render = ob.name not in groups and (not ob.parent or ob.parent.name not in groups)
            assert any(not ob.hide_render for ob in visible)
            render(out, version, imported=imported and GRIP in groups, shots=subset, base=BASE)
    finally:
        for ob in visible:
            ob.hide_render = False


def proofs(out, version):
    scene = bpy.context.scene
    isolated(out, version, CLOSE)
    isolated(out, version, BACK)
    if version == "19":
        render(out, version, shots=[OVERVIEW])
    for frame, view in POSE:
        scene.frame_set(frame)
        render(out, version, shots=[view])
    scene.frame_set(1)
    rotation = Matrix.Rotation(math.radians(38), 4, "Z") @ Matrix.Rotation(math.radians(-21), 4, "X")
    for lamp in scene.objects:
        if lamp.type == "LIGHT":
            assert lamp.parent is None
            lamp.matrix_world = rotation @ Matrix.LocRotScale(lamp.location, lamp.rotation_euler, lamp.scale)
    bpy.context.view_layer.update()
    isolated(out, version, [(name + "-side", *view) for name, *view in CLOSE])


def contours(parts):
    """Sample the exterior silhouettes in the same projections at every quality level."""
    groups = {
        "foregrip_side": ([GRIP], 1, (-2.42, -0.81), (1152, 544), 800),
        "foregrip_under": ([GRIP], 2, (-2.42, -0.16), (1152, 256), 800),
        "lead_top": ([LEAD, PAD], 2, (-1.55, -0.27), (1024, 432), 970),
        "pressure_side": ([PAD], 1, (-1.075, 0.42), (640, 160), 2000),
    }
    masks = {}
    for name, (modules, axis, (left, bottom), (w, h), scale) in groups.items():
        verts = np.vstack([parts[group] for group in modules])
        faces = np.arange(len(verts)).reshape(-1, 3)
        cast = BVHTree.FromPolygons(verts, faces, all_triangles=True).ray_cast
        col = [left + (i + 0.5) / scale for i in range(w)]
        row = [bottom + (j + 0.5) / scale for j in range(h)]
        rays = (((x, 1, y) for y in row for x in col) if axis == 1 else
                ((x, y, 1) for y in row for x in col))
        direction = (0, -1, 0) if axis == 1 else (0, 0, -1)
        hit = np.fromiter((cast(o, direction, 2)[0] is not None for o in rays), bool, count=w*h).reshape(h, w)
        assert hit.any() and not (hit[0].any() or hit[-1].any() or hit[:, 0].any() or hit[:, -1].any())
        masks[name] = hit
    return masks


def glb_points(data, blocks):
    result = {}
    for mesh in data["meshes"]:
        name = mesh["name"]
        if name not in {GRIP, LEAD, PAD}:
            continue
        offset = next(n["translation"] for n in data["nodes"] if n["name"] == name)
        positions = np.vstack([read_batch(data, blocks, p, ("POSITION",)) for p in mesh["primitives"]])
        result[name] = (positions + offset)[:, [0, 2, 1]] * (1, -1, 1)
    return result


def profiles(reference, current):
    limits = {"foregrip_side": 500, "foregrip_under": 300, "lead_top": 650, "pressure_side": 700}
    result = {}
    for name, mask in current.items():
        old = reference[name]
        difference = mask != old
        assert difference.sum() < limits[name], (name, difference.sum())
        # Count changes farther than one axial sample from an edge of the reference.
        interior = difference.copy()
        for axis in (0, 1):
            for shift in (-1, 1):
                other = np.roll(old, shift, axis)
                interior &= (other == old)
        result[name] = {"samples": mask.size, "v18_full_covered": int(old.sum()),
                        "changed": int(difference.sum()), "off_boundary": int(interior.sum())}
    return result


def check_charts(targets):
    dg = bpy.context.evaluated_depsgraph_get()
    for ob, key in targets.items():
        if key not in LOOKS or ob.type != "MESH":
            continue
        ev = ob.evaluated_get(dg)
        mesh = ev.data
        pos = np.array([ev.matrix_world @ v.co for v in mesh.vertices])
        candidates = charts(ob, pos[[loop.vertex_index for loop in mesh.loops]])
        uv = np.array([item.uv for item in mesh.uv_layers[UV].data], float)
        uv[:, 1] = 1 - uv[:, 1]
        chart = np.linalg.norm(candidates - uv[:, None, :], axis=2).argmin(axis=1)
        tri = np.array([tuple(t.loops) for t in mesh.loop_triangles])
        assert not np.any(np.ptp(chart[tri], axis=1)), ob.name
        a, b, c = uv[tri].transpose(1, 0, 2)
        assert np.all((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) !=
                      (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])), ob.name
        # Leave room between the small parts, the switch window and the cable strip.
        for index in set(chart) & {0, 1, 2}:
            tile = candidates[chart == index, index] * SIZE
            u0, v0 = tile.min(axis=0)
            u1, v1 = tile.max(axis=0)
            if key[0] == GRIP:
                assert 7 <= u0 <= u1 <= 1402 and 1287 <= v0 <= v1 <= 1592, ob.name
            elif index == 1:
                assert 5 <= u0 <= u1 <= 1399 and 1606 <= v0 <= v1 <= 1800, ob.name
            else:
                assert u0 >= 1413 and 1478 <= v0 <= v1 <= 1800 and (u1 <= 1899 or v1 <= 1650), ob.name


def check_wire(ob, uv):
    x, y, w, h = WIRE_TILE
    cap = 3 * (ob.data.bevel_resolution * 2 + 2)
    for i in (0, 1):
        island = uv[i * cap:(i + 1) * cap] * SIZE
        assert np.max(np.abs(island - (x + i*w, y + h/2))) < 24
    side = (uv[2 * cap:] * SIZE - (x, y)) / (w, h)
    assert np.allclose(side.min(axis=0), (0, 0), atol=1e-5)
    assert np.allclose(side.max(axis=0), (1, 1), atol=1e-5)
    assert np.max(np.ptp(side.reshape(-1, 3, 2), axis=1)) < 0.10


def seating(parts):
    """Sample the GLB lettering and eight strokes against the corresponding raised fields."""
    labels, strokes, distances = 0, 0, []
    for name, position in parts.items():
        label = name.startswith("Mark • AFG")
        if not label and not name.startswith("AFG • side flutes"):
            continue
        prefix = "AFG • front relief" if label else "AFG • lower shoulder"
        sign = np.sign(position[:, 2].mean())
        field, = (p for n, p in parts.items() if n.startswith(prefix) and sign * p[:, 2].mean() > 0)
        faces = np.arange(len(field)).reshape(-1, 3)
        hit = BVHTree.FromPolygons(field, faces, all_triangles=True).ray_cast
        tri = position.reshape(-1, 3, 3)
        vertices = np.unique(position, axis=0)
        mid = (tri + np.roll(tri, 1, axis=1)) * 0.5
        samples = np.vstack((vertices, np.unique(mid.reshape(-1, 3), axis=0), tri.mean(axis=1)))
        depth = sign * vertices[:, 2]
        for x, y, z in samples:
            surface = hit((x, y, sign * 0.3), (0, 0, -sign), 0.3)[0]
            assert surface is not None, name
            if label:
                distances.append(sign * (z - surface[2]))
            else:
                assert depth.min() < sign * surface[2] < depth.max(), name
        if label:
            labels += 1
        else:
            strokes += 1
    assert (labels, strokes) == (2, 8)
    assert 0 < min(distances) <= max(distances) < 0.0004, (min(distances), max(distances))
    return {"strokes_on_inserts": strokes, "labels": labels, "label_samples": len(distances),
            "hidden": 0, "max_gap_scene_units": float(max(distances))}


def verify_corners(data, blocks, group, primitive, key, targets, parts):
    pivot = next(n["translation"] for n in data["nodes"] if n["name"] == group)
    attrs = ("POSITION", "NORMAL", "TEXCOORD_0") if key in LOOKS else ("POSITION", "NORMAL")
    emitted = read_batch(data, blocks, primitive, attrs)
    xyz = emitted[:, :3].astype(float).reshape(-1, 3, 3)
    cross = np.cross(xyz[:, 1] - xyz[:, 0], xyz[:, 2] - xyz[:, 0])
    normals = emitted[:, 3:6].reshape(-1, 3, 3).mean(axis=1)
    assert np.all(np.sum(cross * normals, axis=1) > 0), key
    dg = bpy.context.evaluated_depsgraph_get()
    offset = 0
    checked = set()
    for ob, slot in targets.items():
        if slot != key:
            continue
        expected = (corners if key in LOOKS else plain_corners)(ob, pivot, dg)
        actual = emitted[offset:offset + len(expected)]
        assert np.array_equal(expected, actual), ob.name
        if ob.type != "FONT":
            check_piece(ob.name, actual[:, :3])
        if ob.name == WIRE:
            check_wire(ob, actual[:, 6:8].astype(float))
        if group == GRIP:
            parts[ob.name] = actual[:, :3].astype(float)
        offset += len(actual)
        checked.add(ob.name)
    assert checked and offset == len(emitted)
    return checked, offset // 3


def compare_glb(path, targets, reference):
    """Compare all retained geometry, scene data, old artwork and animation channels byte for byte."""
    old, before = load_glb(MODELS / path.name.replace("_19", "_18"))
    new, after = load_glb(path)
    for key in ("scene", "scenes", "animations", "extensionsUsed"):
        assert old[key] == new[key]
    for key in ("images", "textures"):
        assert old[key] == new[key][:len(old[key])]
    for image in old["images"]:
        assert before[image["bufferView"]] == after[image["bufferView"]]
    for a, b in zip(old["nodes"], new["nodes"], strict=True):
        if a["name"] == "CSAW":
            a["extras"]["purpose"] = b["extras"]["purpose"]
        assert a == b
    changed, pieces, replaced, preserved = set(), set(), set(), set()
    parts = {}
    unchanged = triangles = previous_zero = previous_opposed = 0
    for a, b in zip(old["meshes"], new["meshes"], strict=True):
        assert {k: v for k, v in a.items() if k != "primitives"} == {k: v for k, v in b.items() if k != "primitives"}
        for p, q in zip(a["primitives"], b["primitives"], strict=True):
            mat = old["materials"][p["material"]]
            finish = new["materials"][q["material"]]
            key = a["name"], mat["name"]
            streams = {p["indices"], *p["attributes"].values()}
            assert p.get("extras") == q.get("extras") and p.get("targets") == q.get("targets")
            for target in p.get("targets", []):
                streams.update(target.values())
            if key not in LOOKS and key not in PLAIN:
                assert p == q and mat == finish
                preserved.update(streams)
                unchanged += 1
                continue
            if key in LOOKS or key == INK:
                assert finish["name"] == (LABEL if key == INK else LOOKS[key][0])
            else:
                assert mat == finish
            assert p["indices"] == q["indices"] and key not in changed
            assert all(q["attributes"][k] == v for k, v in p["attributes"].items())
            changed.add(key)
            replaced.update(streams)
            prev = read_batch(old, before, p, ("POSITION", "NORMAL")).astype(float).reshape(-1, 3, 6)
            previous_zero += zero_area(prev[:, :, :3].reshape(-1, 3))
            a0, a1, a2 = prev[:, :, :3].transpose(1, 0, 2)
            opposed = np.sum(np.cross(a1 - a0, a2 - a0) * prev[:, :, 3:].mean(axis=1), axis=1) < 0
            previous_opposed += int(opposed.sum())
            checked, count = verify_corners(new, after, a["name"], q, key, targets, parts)
            assert pieces.isdisjoint(checked)
            pieces.update(checked)
            triangles += count
    assert changed == LOOKS.keys() | PLAIN and pieces == {o.name for o in targets}
    assert replaced.isdisjoint(preserved) and unchanged == 179
    for i, acc in enumerate(old["accessors"]):
        if i not in replaced:
            assert acc == new["accessors"][i]
            view = acc["bufferView"]
            assert before[view] == after[view]
    return {"unchanged_meshes": len(old["meshes"]) - 3, "unchanged_primitives": unchanged,
            "retextured_primitives": len(LOOKS), "other_rebuilt_primitives": len(PLAIN),
            "checked_pieces": len(pieces), "checked_triangles": triangles,
            "v18_zero_area": previous_zero, "v19_zero_area": 0,
            "v18_opposed_mean_normals": previous_opposed, "opposed_mean_normals": 0,
            "nonmanifold_edges": 0, "self_intersections": 0, "cross_chart_triangles": 0,
            "seating": seating(parts), "profiles": profiles(reference, contours(glb_points(new, after)))}


def fonts():
    return {ob.name: ob.data.body for ob in bpy.context.scene.objects if ob.type == "FONT"}


def wire_shape():
    spline, = bpy.data.objects[WIRE].data.splines
    assert spline.type == "BEZIER" and len(spline.bezier_points) == 12
    return [(tuple(p.co), tuple(p.handle_left), tuple(p.handle_right), p.radius, p.tilt)
            for p in spline.bezier_points]


def check_materials(targets, slots, new_slots):
    """Check the editable project, including texture transforms on the live curve."""
    changed = {name for name in slots if slots[name] != new_slots[name]}
    assert changed == {ob.name for ob, key in targets.items() if key in LOOKS or key == INK}
    assert len(targets) == 94 and sum(o.type == "FONT" for o in targets) == 2
    assert [o.name for o in targets if o.type == "CURVE"] == [WIRE]
    for ob, key in targets.items():
        if key == INK:
            assert ob.type == "FONT" and new_slots[ob.name] == (LABEL,)
        if key not in LOOKS:
            continue
        nodes = ob.data.materials[0].node_tree.nodes
        shader, = (n for n in nodes if n.type == "BSDF_PRINCIPLED")
        assert all(shader.inputs[k].is_linked for k in ("Base Color", "Metallic", "Roughness", "Normal"))
        if ob.name == WIRE:
            assert new_slots[ob.name] == (CABLE,)
            mapping, = (n for n in nodes if n.type == "VECT_MATH" and n.operation == "MULTIPLY_ADD")
            assert all(n.inputs["Vector"].links[0].from_node == mapping for n in nodes if n.type == "TEX_IMAGE")
            x, y, w, h = WIRE_TILE
            assert tuple(mapping.inputs[1].default_value) == (w/SIZE, h/SIZE, 1)
            assert tuple(mapping.inputs[2].default_value) == (x/SIZE, 1-(y+h)/SIZE, 0)
        else:
            assert ob.data.uv_layers.active.name == UV and new_slots[ob.name] == (LOOKS[key][0],)
    return changed


def main():
    if not bpy.app.background:
        raise RuntimeError("Use background Blender to avoid replacing the open document.")
    renders = ROOT / "renders"
    renders.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="review19-", dir=renders))
    proof = "--render" in sys.argv
    baseline, cuts, original, slots = snapshot(BASE)
    masks = contours(glb_points(*load_glb(MODELS / "CSAW_18.glb")))
    wire = wire_shape()
    text = fonts()
    offsets = profile_offsets()
    if proof:
        proofs(out, "18")
    current, new_cuts, other, new_slots = snapshot(MODELS / "CSAW_19.blend")
    assert original.keys() == other.keys() and cuts == new_cuts and text == fonts()
    assert wire == wire_shape()
    moved = {name for name, data in original.items() if data[2] != other[name][2]}
    assert len(moved) == 10 and moved == {n for n in original if n.startswith(("AFG • side flutes", "Mark • AFG"))}
    for name, data in original.items():
        assert data[:2] == other[name][:2] and data[3] == other[name][3], name
    assert np.array_equal(current, baseline) and np.array_equal(offsets, profile_offsets())
    targets = objects()
    changed = check_materials(targets, slots, new_slots)
    result = {
        "blender": bpy.app.version_string, "objects": len(original),
        "unchanged_base_meshes": sum(v[0] == "MESH" for v in original.values()),
        "unchanged_text": len(text), "unchanged_bezier_points": len(wire),
        "adjusted_local_transforms": sorted(moved),
        "changed_material_slots": sorted(changed), "packed_png": check_images(21),
        "modules": len(current[0]), "cuts": len(cuts), "frames": len(current),
        "max_matrix_error": float(np.max(np.abs(current - baseline))), "reimport": {},
    }
    if proof:
        proofs(out, "19")
    variants = [("", 785530), ("_Lite", 431971)]
    for suffix, count in variants:
        path = MODELS / f"CSAW_19{suffix}.glb"
        assert verify_model(path) == count
        if suffix:
            lite_segments(targets)
        check_charts(targets)
        report = compare_glb(path, targets, masks)
        result["reimport"][path.name] = report
    for suffix, count in variants:
        path = MODELS / f"CSAW_19{suffix}.glb"
        report = result["reimport"][path.name]
        report.update(reimport(path, count, baseline, expected_images=21))
        report["compact"] = check_compact(offsets)
        if proof:
            isolated(out, "19-lite" if suffix else "19-full", CLOSE, imported=True)
    report = json.dumps(result, ensure_ascii=False, indent=2)
    (out / "checks19.json").write_text(report + "\n", encoding="utf-8", newline="\n")
    print(report, "\nVerified", out)


if __name__ == "__main__":
    main()
