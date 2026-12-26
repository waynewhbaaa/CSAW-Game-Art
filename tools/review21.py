"""Compare the V21 artwork with V20, reimport both glTF variants and optionally render the review set."""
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
from finish21 import PADDLE, SELECTOR, SIZE, charts, panel_for, piece
from review14 import check_images, render, snapshot
from review16 import check_piece, read_batch, reimport, zero_area
from review17 import check_compact, profile_offsets
from review19 import fonts, wire_shape
from switches21 import LOOKS, MODELS, PLAIN, UV, corners, lite_segments, objects, plain_corners

BASE = MODELS / "CSAW_20.blend"
CLOSE = [
    ("selector", (0.978, -0.198, -0.356), (0.31, -1, 0.38), 0.451, 1848, 1056),
    ("ribs", (1.042, 0.211, -0.379), (0.45, 1, 0.66), 0.203, 1600, 1200),
    ("paddle", (0.329, -0.217, -0.21), (-0.42, -1, 0.20), 0.428, 1272, 1680),
    ("bars", (0.33, -0.24, -0.124), (0.644, -1, -0.35), 0.25, 1600, 1200),
]
BACK = [
    ("selector-back", (0.987, 0.20, -0.358), (-0.286, 1, 0.20), 0.475, 1848, 1056),
    ("ribs-back", (1.046, -0.215, -0.379), (0.55, -1, -0.44), 0.201, 1600, 1200),
    ("paddle-back", (0.329, -0.215, -0.21), (0.922, -1, -0.13), 0.439, 1272, 1680),
    ("bars-back", (0.33, -0.236, -0.119), (-0.85, -1, 0.68), 0.267, 1600, 1200),
]
POSE = [
    (235, ("selector-pose", (0.948, -0.202, -0.43), (-0.283, -1, 0.08), 0.658, 1848, 1056)),
    (315, ("ribs-pose", (0.882, 0.21, -0.425), (0.28, 1, 0.095), 0.353, 1600, 1200)),
    (443, ("paddle-pose", (0.329, -0.221, -0.229), (-0.57, -1, 0.149), 0.585, 1272, 1680)),
    (452, ("bars-pose", (0.332, -0.217, -0.121), (0.72, -1, 0.136), 0.386, 1600, 1200)),
]
OVERVIEW = ("overview", (0, 0, -0.415), (0.33, 1, 0.24), 8.82, 2304, 1024)


def proofs(out, version):
    scene = bpy.context.scene
    render(out, version, shots=CLOSE + BACK)
    if version == "21":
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
    render(out, version, shots=[(name + "-side", *view) for name, *view in CLOSE])


def contours(parts):
    """Sample the exterior silhouettes in the same projections at every quality level."""
    groups = {
        "selector_side": ([SELECTOR], 1, (0.858, -0.448), (720, 336), 2500),
        "selector_top": ([SELECTOR], 2, (0.858, -0.233), (512, 816), 1750),
        "paddle_face": ([PADDLE], 1, (0.23, -0.401), (400, 752), 2000),
        "paddle_edge": ([PADDLE], 0, (-0.26, -0.395), (216, 864), 2400),
    }
    masks = {}
    for name, (modules, axis, (left, bottom), (w, h), scale) in groups.items():
        verts = np.vstack([parts[group] for group in modules])
        faces = np.arange(len(verts)).reshape(-1, 3)
        cast = BVHTree.FromPolygons(verts, faces, all_triangles=True).ray_cast
        col = [left + (i + 0.5) / scale for i in range(w)]
        row = [bottom + (j + 0.5) / scale for j in range(h)]
        order = [[2, 0, 1], [0, 2, 1], [0, 1, 2]][axis]
        rays = ((x, y, 2) for y in row for x in col)
        direction = tuple(-1 if i == axis else 0 for i in range(3))
        hit = np.fromiter((cast(tuple(v[i] for i in order), direction, 3)[0] is not None for v in rays),
                          bool, count=w * h).reshape(h, w)
        assert hit.any() and not (hit[0].any() or hit[-1].any() or hit[:, 0].any() or hit[:, -1].any())
        masks[name] = hit
    return masks


def glb_points(data, blocks):
    result = {}
    for mesh in data["meshes"]:
        name = mesh["name"]
        if name not in {SELECTOR, PADDLE}:
            continue
        offset = next(n["translation"] for n in data["nodes"] if n["name"] == name)
        positions = np.vstack([read_batch(data, blocks, p, ("POSITION",)) for p in mesh["primitives"]])
        result[name] = (positions + offset)[:, [0, 2, 1]] * (1, -1, 1)
    return result


def profiles(reference, current):
    limits = {"selector_side": 520, "selector_top": 1980, "paddle_face": 710, "paddle_edge": 1120}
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
        result[name] = {"samples": mask.size, "v20_full_covered": int(old.sum()),
                        "changed": int(difference.sum()), "off_boundary": int(interior.sum())}
    return result


def check_charts(targets):
    dg = bpy.context.evaluated_depsgraph_get()
    for ob, key in targets.items():
        if key not in LOOKS:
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
        # Leave at least five normal-map texels to the edge of the assigned tile.
        for index in set(chart):
            marked = index == 3 or piece(ob) == "index"
            x, y, w, h = panel_for(ob)[-1] if marked else (426, 848, 598, 176)
            xy = uv[chart == index] * SIZE
            assert np.all(xy.min(axis=0) >= (x + 5, y + 5)), ob.name
            assert np.all(xy.max(axis=0) <= (x + w - 5, y + h - 5)), ob.name


def tree(points):
    return BVHTree.FromPolygons(points, np.arange(len(points)).reshape(-1, 3), all_triangles=True)


def dash_clearance(data, blocks):
    """Compare the projected extents of the ivory mark and the dark centre disc on both sides."""
    mesh, = (m for m in data["meshes"] if m["name"] == SELECTOR)
    materials = {data["materials"][p["material"]]["name"]: p for p in mesh["primitives"]}
    key, = (k for k in materials if k.endswith(("Screen ink", "ivory dash")))
    marks = read_batch(data, blocks, materials[key], ("POSITION",))
    discs = read_batch(data, blocks, materials["05 • Recess"], ("POSITION",))
    gaps, overlaps = [], 0
    for side in (-1, 1):
        mark = marks[side * marks[:, 2] > 0]
        disc = discs[side * discs[:, 2] > 0]
        gaps.append(float(disc[:, 0].min() - mark[:, 0].max()))
        overlaps += int(bool(tree(mark).overlap(tree(disc))))
    return {"min_projected_gap": min(gaps), "sides_intersecting": overlaps}


def details(parts):
    """Check the two marks and each distinct raised stroke against the corresponding panel."""
    centers = {SELECTOR: [], PADDLE: []}
    tested = 0
    for name, position in parts.items():
        if name.startswith("Selector • traction"):
            group, backing, axis, count = SELECTOR, "Selector • handle", 0, 6
        elif name.startswith("Selector • index"):
            group, backing, axis, count = SELECTOR, "Selector • pointer", 0, 1
        elif name == "Paddle • serrations":
            group, backing, axis, count = PADDLE, "Paddle • raised face", 1, 8
        else:
            continue
        sign = np.sign(position[:, 2].mean())
        field, = (p for n, p in parts.items() if n.startswith(backing) and sign * p[:, 2].mean() > 0)
        cast = tree(field).ray_cast
        cap = (sign * field[:, 2]).max()
        points = np.unique(position, axis=0)
        points = points[points[:, axis].argsort()]
        cuts = np.flatnonzero(np.diff(points[:, axis]) > 0.006) + 1 if count > 1 else []
        strokes = np.split(points, cuts)
        assert len(strokes) == count, (name, len(strokes))
        for stroke in strokes:
            depth = sign * stroke[:, 2]
            assert depth.min() < cap < depth.max(), name
            center = (stroke.min(axis=0) + stroke.max(axis=0)) / 2
            center[2] = sign * depth.max()
            centers[group].append(center)
            for x, y, z in stroke:
                p = cast((x, y, 0.36 * sign), (0, 0, -sign), 0.36)[0]
                assert p is not None and abs(sign * p.z - cap) < 1e-6, name
            tested += len(stroke)
    assert (len(centers[SELECTOR]), len(centers[PADDLE])) == (14, 8)
    return centers, tested


def visibility(data, blocks, poses, parts):
    """Test each crest from its decorated side, including both receiver meshes at each frame."""
    centers, tested = details(parts)
    matrices = poses.reshape(len(poses), 22, 4, 4)
    for mesh in data["meshes"]:
        name = mesh["name"]
        if name not in {SELECTOR, PADDLE, "02_Upper receiver", "03_Lower receiver"}:
            continue
        points = np.vstack([read_batch(data, blocks, p, ("POSITION",)) for p in mesh["primitives"]])
        # Node-local glTF Y-up to Blender Z-up, matching the matrices in the original animation.
        cast = tree(points[:, [0, 2, 1]] * (1, -1, 1)).ray_cast
        target = int(name[:2]) - 1
        for group, samples in centers.items():
            if name in centers and group != name:
                continue
            near = np.array(samples)[:, [0, 2, 1]] * (1, -1, 1)
            side = np.column_stack((np.zeros(len(near)), np.sign(near[:, 1]), np.zeros(len(near))))
            if group == name:
                for p, d in zip(near, side, strict=True):
                    hit = cast(p + d, -d, 1.01)[0]
                    assert hit is not None and np.linalg.norm(p - hit) < 1e-5, (name, p, hit)
                continue
            relative = np.linalg.inv(matrices[:, target]) @ matrices[:, int(group[:2]) - 1]
            for frame, transform in enumerate(relative, 1):
                directions = side @ transform[:3, :3].T
                starts = near @ transform[:3, :3].T + transform[:3, 3]
                for p, d in zip(starts, directions, strict=True):
                    assert cast(p, d)[0] is None, (name, group, frame, p)
    return {"relief_strokes": 20, "paint_marks": 2, "vertices_on_panels": tested,
            "frames": len(poses), "centers_per_frame": 22, "hidden_by_receiver": 0}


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
        check_piece(ob.name, actual[:, :3])
        parts[ob.name] = actual[:, :3].astype(float)
        offset += len(actual)
        checked.add(ob.name)
    assert checked and offset == len(emitted)
    return checked, offset // 3


def compare_glb(path, targets, reference, poses):
    """Compare all retained geometry, scene data, old artwork and animation channels byte for byte."""
    old, before = load_glb(MODELS / path.name.replace("_21", "_20"))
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
            if key in LOOKS:
                assert finish["name"] == LOOKS[key][0]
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
    assert replaced.isdisjoint(preserved) and unchanged == 190
    for i, acc in enumerate(old["accessors"]):
        if i not in replaced:
            assert acc == new["accessors"][i]
            view = acc["bufferView"]
            assert before[view] == after[view]
    dash = dash_clearance(new, after)
    assert dash["min_projected_gap"] > 0 and not dash["sides_intersecting"]
    return {"unchanged_meshes": len(old["meshes"]) - 2, "unchanged_primitives": unchanged,
            "retextured_primitives": len(LOOKS), "other_rebuilt_primitives": len(PLAIN),
            "checked_pieces": len(pieces), "checked_triangles": triangles,
            "v20_zero_area": previous_zero, "v21_zero_area": 0,
            "v20_opposed_mean_normals": previous_opposed, "opposed_mean_normals": 0,
            "nonmanifold_edges": 0, "self_intersections": 0, "cross_chart_triangles": 0,
            "v20_dash": dash_clearance(old, before), "dash": dash,
            "visibility": visibility(new, after, poses, parts),
            "profiles": profiles(reference, contours(glb_points(new, after)))}


def check_materials(targets, slots, new_slots):
    """Check the editable project, including the two pale marks."""
    changed = {name for name in slots if slots[name] != new_slots[name]}
    assert changed == {ob.name for ob, key in targets.items() if key in LOOKS}
    assert len(targets) == 23 and len(changed) == 19
    for ob, key in targets.items():
        if key not in LOOKS:
            continue
        nodes = ob.data.materials[0].node_tree.nodes
        shader, = (n for n in nodes if n.type == "BSDF_PRINCIPLED")
        assert all(shader.inputs[k].is_linked for k in ("Base Color", "Metallic", "Roughness", "Normal"))
        assert ob.data.uv_layers.active.name == UV and new_slots[ob.name] == (LOOKS[key][0],)
    return changed


def main():
    if not bpy.app.background:
        raise RuntimeError("Use background Blender to avoid replacing the open document.")
    renders = ROOT / "renders"
    renders.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="review21-", dir=renders))
    proof = "--render" in sys.argv
    baseline, cuts, original, slots = snapshot(BASE)
    masks = contours(glb_points(*load_glb(MODELS / "CSAW_20.glb")))
    wire = wire_shape()
    text = fonts()
    offsets = profile_offsets()
    if proof:
        proofs(out, "20")
    current, new_cuts, other, new_slots = snapshot(MODELS / "CSAW_21.blend")
    assert original.keys() == other.keys() and cuts == new_cuts and text == fonts()
    assert wire == wire_shape()
    moved = {name for name, data in original.items() if data[2] != other[name][2]}
    assert moved == {"Paddle • serrations", "Selector • index", "Selector • index.001",
                     "Selector • traction", "Selector • traction.001"}, moved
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
        "changed_material_slots": sorted(changed), "packed_png": check_images(27),
        "modules": len(current[0]), "cuts": len(cuts), "frames": len(current),
        "max_matrix_error": float(np.max(np.abs(current - baseline))), "reimport": {},
    }
    if proof:
        proofs(out, "21")
    variants = [("", 784574), ("_Lite", 431845)]
    for suffix, count in variants:
        path = MODELS / f"CSAW_21{suffix}.glb"
        assert verify_model(path) == count
        if suffix:
            lite_segments(targets)
        check_charts(targets)
        report = compare_glb(path, targets, masks, baseline)
        result["reimport"][path.name] = report
    for suffix, count in variants:
        path = MODELS / f"CSAW_21{suffix}.glb"
        report = result["reimport"][path.name]
        report.update(reimport(path, count, baseline, expected_images=27))
        report["compact"] = check_compact(offsets)
        if proof:
            render(out, "21-lite" if suffix else "21-full", imported=True, shots=CLOSE, base=BASE)
    report = json.dumps(result, ensure_ascii=False, indent=2)
    (out / "checks21.json").write_text(report + "\n", encoding="utf-8", newline="\n")
    print(report, "\nVerified", out)


if __name__ == "__main__":
    main()
