"""Compare the V20 artwork with V19, reimport both glTF variants and optionally render the review set."""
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
from controls20 import INK, LABEL, LOOKS, MODELS, PLAIN, UV, corners, lite_segments, objects, plain_corners
from finish20 import BLADE, HANDLE, TRIGGER, WING, charts
from metal16 import lite_segments as metal_lite
from review14 import check_images, render, snapshot
from review16 import check_piece, read_batch, reimport, zero_area
from review17 import check_compact, profile_offsets
from review19 import fonts, wire_shape

BASE = MODELS / "CSAW_19.blend"
CLOSE = [
    ("blade", (0.623, 0.0, -0.663), (-0.255, 1, -0.22), 0.915, 1848, 1056),
    ("curve", (0.631, 0, -0.637), (-1.15, 1, -0.262), 0.417, 1600, 1200),
    ("handle", (1.304, 0, 0.25), (0.54, -0.095, 1), 0.851, 1848, 1056),
    ("wing", (1.319, 0.212, 0.248), (0.82, 0.685, 0.69), 0.427, 1600, 1200),
]
BACK = [
    ("blade-back", (0.623, 0, -0.646), (-0.4, -1, -0.235), 0.898, 1848, 1056),
    ("curve-back", (0.635, 0, -0.638), (0.52, -1, -0.232), 0.413, 1600, 1200),
    ("handle-back", (1.302, 0, 0.249), (1, 0.275, -0.67), 0.813, 1848, 1056),
    ("wing-back", (1.31, -0.209, 0.255), (0.95, -0.5, 0.43), 0.384, 1600, 1200),
]
POSE = [
    (254, ("blade-pose", (0.655, 0, -0.652), (-0.161, -1, -0.18), 1.178, 1848, 1056)),
    (337, ("curve-pose", (0.675, 0, -0.646), (-0.631, 1, -0.273), 0.538, 1600, 1200)),
    (185, ("handle-pose", (1.682, 0, 0.239), (0.53, -0.33, 1), 1.378, 1848, 1056)),
    (178, ("wing-pose", (1.84, 0.179, 0.251), (1, 0.89, 0.66), 0.605, 1600, 1200)),
]
OVERVIEW = ("overview", (0, 0, -0.415), (0.33, 1, 0.24), 8.82, 2304, 1024)


def isolated(out, version, views, imported=False):
    scene = bpy.context.scene
    visible = [o for o in scene.objects if o.type in {"MESH", "FONT", "CURVE"} and not o.hide_render]
    try:
        for group, subset in [(None, views[:1]), (TRIGGER, views[1:2]), (HANDLE, views[2:])]:
            for ob in visible:
                ob.hide_render = bool(group and ob.name != group and (not ob.parent or ob.parent.name != group))
            assert any(not ob.hide_render for ob in visible)
            render(out, version, imported=imported and group is None, shots=subset, base=BASE)
    finally:
        for ob in visible:
            ob.hide_render = False


def proofs(out, version):
    scene = bpy.context.scene
    isolated(out, version, CLOSE)
    isolated(out, version, BACK)
    if version == "20":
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
        "trigger_side": ([TRIGGER], 1, (0.536, -0.783), (384, 592), 2000),
        "trigger_front": ([TRIGGER], 0, (-0.055, -0.783), (224, 592), 2000),
        "handle_top": ([HANDLE], 2, (0.652, -0.352), (896, 704), 1000),
        "handle_rear": ([HANDLE], 0, (-0.352, 0.190), (1128, 208), 1600),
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
        if name not in {TRIGGER, HANDLE}:
            continue
        offset = next(n["translation"] for n in data["nodes"] if n["name"] == name)
        positions = np.vstack([read_batch(data, blocks, p, ("POSITION",)) for p in mesh["primitives"]])
        result[name] = (positions + offset)[:, [0, 2, 1]] * (1, -1, 1)
    return result


def profiles(reference, current):
    limits = {"trigger_side": 600, "trigger_front": 350, "handle_top": 425, "handle_rear": 745}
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
        result[name] = {"samples": mask.size, "v19_full_covered": int(old.sum()),
                        "changed": int(difference.sum()), "off_boundary": int(interior.sum())}
    return result


def sweep(data, blocks):
    """Measure the change in interpolated shading normals along the curved face."""
    mesh, = (m for m in data["meshes"] if m["name"] == TRIGGER)
    offset = next(n["translation"] for n in data["nodes"] if n["name"] == TRIGGER)
    p, = mesh["primitives"]
    has_uv = "TEXCOORD_0" in p["attributes"]
    attrs = ("POSITION", "NORMAL") + (("TEXCOORD_0",) if has_uv else ())
    batch = read_batch(data, blocks, p, attrs).astype(float)
    points = batch[:, :3] + offset
    faces = np.arange(len(batch)).reshape(-1, 3)
    cast = BVHTree.FromPolygons(points, faces, all_triangles=True).ray_cast
    normals, path = [], []
    for y in np.linspace(-0.55, -0.738, 189):
        hit, _, i, _ = cast((0.40, y, 0), (1, 0, 0))
        assert hit is not None
        tri = faces[i]
        yz = np.column_stack((points[tri, 1:], np.ones(3)))
        weights = np.linalg.solve(yz.T, (hit.y, hit.z, 1))
        assert weights.min() > -1e-3
        normal = weights @ batch[tri, 3:6]
        normals.append(normal / np.linalg.norm(normal))
        if has_uv:
            path.append(weights @ batch[tri, 6:])
    if has_uv:
        uv = np.array(path)
        delta = np.diff(uv[:, 0])
        assert np.all((delta > 0) & (delta < 0.004)), (delta.min(), delta.max())
        assert np.ptp(uv[:, 1]) < 0.0001
    cos = np.sum(np.array(normals[1:]) * np.array(normals[:-1]), axis=1)
    return float(np.degrees(np.arccos(np.clip(cos, -1, 1))).max())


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
        if ob.name == BLADE:
            chart = np.minimum(chart, 2)  # The extra choices wrap at the two ends of the strip.
        tri = np.array([tuple(t.loops) for t in mesh.loop_triangles])
        assert not np.any(np.ptp(chart[tri], axis=1)), ob.name
        a, b, c = uv[tri].transpose(1, 0, 2)
        assert np.all((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) !=
                      (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])), ob.name
        if ob.name == BLADE:
            band = tri[chart[tri[:, 0]] == 2]
            assert np.max(np.ptp(uv[band, 0], axis=1)) < 0.1
            assert np.max(np.ptp(uv[band, 1], axis=1)) < 0.11


def seating(parts):
    """Check the grey text and both round details against their actual GLB backing faces."""
    seats, distances = 0, []
    for name, position in parts.items():
        label = name == "Mark • X  /  02"
        if not label and not name.startswith("Seat."):
            continue
        if label:
            field = parts["Handle • center channel"]
        else:
            sign = np.sign(position[:, 2].mean())
            field, = (p for n, p in parts.items() if n.startswith(WING) and sign * p[:, 2].mean() > 0)
        faces = np.arange(len(field)).reshape(-1, 3)
        hit = BVHTree.FromPolygons(field, faces, all_triangles=True).ray_cast
        samples = np.unique(position, axis=0)
        if label:
            tri = position.reshape(-1, 3, 3)
            mid = (tri + np.roll(tri, 1, axis=1)) * 0.5
            samples = np.vstack((samples, np.unique(mid.reshape(-1, 3), axis=0), tri.mean(axis=1)))
        heights = []
        for x, y, z in samples:
            surface = hit((x, 0.17, z), (0, -1, 0), 0.2)[0]
            assert surface is not None, name
            heights.append(surface.y)
            if label:
                distances.append(y - surface.y)
        if not label:
            assert position[:, 1].min() < min(heights) <= max(heights) < position[:, 1].max(), name
            assert np.ptp(heights) < 1e-5, name
            seats += 1
    assert seats == 2 and 0 < min(distances) <= max(distances) < 0.0004
    return {"seats_on_wings": seats, "label_samples": len(distances),
            "hidden": 0, "max_gap_scene_units": float(max(distances))}


def guard_clearance(data, blocks, poses):
    """Check the exported blade and lower arc for visual overlap at each sampled frame."""
    guard = bpy.data.objects["Guard • lower arc"]
    group = guard.parent.name
    assert group == "03_Lower receiver"
    pivot = next(n["translation"] for n in data["nodes"] if n["name"] == group)
    reference = plain_corners(guard, pivot, bpy.context.evaluated_depsgraph_get())[:, :3]
    mesh, = (m for m in data["meshes"] if m["name"] == group)
    p, = (p for p in mesh["primitives"] if data["materials"][p["material"]]["name"] == guard.data.materials[0].name)
    batch = read_batch(data, blocks, p, ("POSITION",))
    start, = (i for i in np.flatnonzero(np.all(batch == reference[0], axis=1))
              if np.array_equal(batch[i:i + len(reference)], reference))
    arc = batch[start:start + len(reference)][:, [0, 2, 1]] * (1, -1, 1)
    tree = BVHTree.FromPolygons(arc, np.arange(len(arc)).reshape(-1, 3), all_triangles=True)
    mesh, = (m for m in data["meshes"] if m["name"] == TRIGGER)
    p, = mesh["primitives"]
    blade = read_batch(data, blocks, p, ("POSITION",))[:, [0, 2, 1]] * (1, -1, 1)
    faces = np.arange(len(blade)).reshape(-1, 3)
    matrices = poses.reshape(len(poses), 22, 4, 4)
    relative = np.linalg.inv(matrices[:, 2]) @ matrices[:, 18]
    for frame, transform in enumerate(relative, 1):
        sampled = blade @ transform[:3, :3].T + transform[:3, 3]
        assert not tree.overlap(BVHTree.FromPolygons(sampled, faces, all_triangles=True)), frame
    return {"frames": len(poses), "intersections_with_lower_arc": 0}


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
        if group == HANDLE:
            parts[ob.name] = actual[:, :3].astype(float)
        offset += len(actual)
        checked.add(ob.name)
    assert checked and offset == len(emitted)
    return checked, offset // 3


def compare_glb(path, targets, reference, poses):
    """Compare all retained geometry, scene data, old artwork and animation channels byte for byte."""
    old, before = load_glb(MODELS / path.name.replace("_20", "_19"))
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
    assert replaced.isdisjoint(preserved) and unchanged == 192
    for i, acc in enumerate(old["accessors"]):
        if i not in replaced:
            assert acc == new["accessors"][i]
            view = acc["bufferView"]
            assert before[view] == after[view]
    step = sweep(new, after)
    assert step < 0.5, step
    return {"unchanged_meshes": len(old["meshes"]) - 2, "unchanged_primitives": unchanged,
            "retextured_primitives": len(LOOKS), "other_rebuilt_primitives": len(PLAIN),
            "checked_pieces": len(pieces), "checked_triangles": triangles,
            "v19_zero_area": previous_zero, "v20_zero_area": 0,
            "v19_opposed_mean_normals": previous_opposed, "opposed_mean_normals": 0,
            "nonmanifold_edges": 0, "self_intersections": 0, "cross_chart_triangles": 0,
            "inner_curve": {"samples": 189, "v19_max_step_degrees": sweep(old, before), "max_step_degrees": step},
            "guard": guard_clearance(new, after, poses),
            "seating": seating(parts), "profiles": profiles(reference, contours(glb_points(new, after)))}


def check_materials(targets, slots, new_slots):
    """Check the editable project, including the little grey label."""
    changed = {name for name in slots if slots[name] != new_slots[name]}
    assert changed == {ob.name for ob, key in targets.items() if key in LOOKS or key == INK}
    assert len(targets) == 20 and sum(o.type == "FONT" for o in targets) == 1
    for ob, key in targets.items():
        if key == INK:
            assert ob.type == "FONT" and new_slots[ob.name] == (LABEL,)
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
    out = Path(tempfile.mkdtemp(prefix="review20-", dir=renders))
    proof = "--render" in sys.argv
    baseline, cuts, original, slots = snapshot(BASE)
    masks = contours(glb_points(*load_glb(MODELS / "CSAW_19.glb")))
    wire = wire_shape()
    text = fonts()
    offsets = profile_offsets()
    if proof:
        proofs(out, "19")
    current, new_cuts, other, new_slots = snapshot(MODELS / "CSAW_20.blend")
    assert original.keys() == other.keys() and cuts == new_cuts and text == fonts()
    assert wire == wire_shape()
    moved = {name for name, data in original.items() if data[2] != other[name][2]}
    details = {f"{item}.{suffix}" for item in ("Recess", "Seat", "Socket head") for suffix in ("004", "005")}
    assert moved == details | {"Mark • X  /  02"}, moved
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
        "changed_material_slots": sorted(changed), "packed_png": check_images(24),
        "modules": len(current[0]), "cuts": len(cuts), "frames": len(current),
        "max_matrix_error": float(np.max(np.abs(current - baseline))), "reimport": {},
    }
    if proof:
        proofs(out, "20")
    variants = [("", 785038), ("_Lite", 431957)]
    for suffix, count in variants:
        path = MODELS / f"CSAW_20{suffix}.glb"
        assert verify_model(path) == count
        if suffix:
            lite_segments(targets)
            metal_lite([bpy.data.objects["Guard • lower arc"]])
        check_charts(targets)
        report = compare_glb(path, targets, masks, baseline)
        result["reimport"][path.name] = report
    for suffix, count in variants:
        path = MODELS / f"CSAW_20{suffix}.glb"
        report = result["reimport"][path.name]
        report.update(reimport(path, count, baseline, expected_images=24))
        report["compact"] = check_compact(offsets)
        if proof:
            isolated(out, "20-lite" if suffix else "20-full", CLOSE, imported=True)
    report = json.dumps(result, ensure_ascii=False, indent=2)
    (out / "checks20.json").write_text(report + "\n", encoding="utf-8", newline="\n")
    print(report, "\nVerified", out)


if __name__ == "__main__":
    main()
