"""Compare the V22 artwork with V21, reimport both glTF variants and optionally render the review set."""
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
from contour22 import BASE, FINISH, MODELS, SOURCES, UV, corners, lite_segments, objects, separate, source_bounds
from finish22 import BARS, CAP, GROUP, GUARD, LEVER, PAD, PLATE, SIZE, TRIM, charts, panel_for
from review14 import check_images, render, snapshot
from review16 import check_piece, read_batch, reimport
from review17 import check_compact, profile_offsets
from review19 import fonts, wire_shape
from review20 import guard_clearance
from review21 import tree

CLOSE = [
    ("button", (0.29, 0.202, -0.428), (-0.45, 1, 0.28), 0.378, 1600, 1200),
    ("lever", (0.236, -0.212, -0.426), (0.31, -1, 0.45), 0.459, 1848, 1056),
    ("guard", (0.565, -0.081, -0.694), (-0.28, -1, 0.257), 0.861, 1848, 1056),
    ("bow", (0.568, 0, -0.775), (0.288, -1, 0.525), 0.602, 1600, 1200),
]
BACK = [
    ("button-back", (0.29, 0.216, -0.42), (0.7, 1, -0.4), 0.274, 1600, 1200),
    ("lever-back", (0.235, -0.212, -0.434), (-0.42, -1, -0.42), 0.44, 1848, 1056),
    ("guard-back", (0.624, 0.018, -0.714), (0.28, 1, -0.095), 0.867, 1848, 1056),
    ("bow-back", (0.544, 0.035, -0.809), (0.413, 1, -0.726), 0.66, 1600, 1200),
]
POSE = [
    (389, ("button-pose", (0.246, 0.117, -0.621), (-0.62, 1, 0.13), 1.064, 1600, 1200)),
    (450, ("lever-pose", (0.265, -0.174, -0.351), (0.137, -1, 0.127), 0.632, 1848, 1056)),
    (254, ("guard-pose", (0.604, 0.06, -0.67), (-0.14, 1, 0.29), 1.008, 1848, 1056)),
    (337, ("bow-pose", (0.577, -0.057, -0.733), (-0.32, -1, 0.422), 0.683, 1600, 1200)),
]
OVERVIEW = ("overview", (0, 0, -0.415), (0.33, 1, 0.24), 8.82, 2304, 1024)


def proofs(out, version):
    scene = bpy.context.scene
    render(out, version, shots=CLOSE + BACK)
    if version == "22":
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
        "pad": ([PAD, BARS], 1, (0.225, -0.52), (416, 640), 3200),
        "lever": ([LEVER, CAP], 1, (0.048, -0.514), (768, 384), 2000),
        "guard_side": ([GUARD], 1, (0.22, -0.92), (800, 440), 1000),
        "guard_bottom": ([GUARD], 2, (0.215, -0.124), (1000, 310), 1250),
    }
    masks = {}
    for name, (modules, axis, (left, bottom), (w, h), scale) in groups.items():
        verts = np.vstack([parts[group][:, [0, 2, 1]] for group in modules]) * (1, -1, 1)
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


def profiles(reference, current):
    result = {}
    for name, mask in current.items():
        old = reference[name]
        n = int((old != mask).sum())
        # The reverse accent was repositioned. Keep the other outlines close to the original.
        if name != "lever":
            assert n < mask.size * 0.014, (name, n)
        result[name] = {"samples": mask.size, "v21_full_covered": int(old.sum()), "changed": n}
    return result


def sweep(batch):
    """Sample the inner wall radially and the outer bottom vertically in the median plane."""
    points = batch[:, :3]
    faces = np.arange(len(batch)).reshape(-1, 3)
    cast = BVHTree.FromPolygons(points, faces, all_triangles=True).ray_cast
    center = np.array((0.583, -0.611, 0))
    result = {}
    for inside in (True, False):
        normals, path = [], []
        for t in np.linspace(0, 1, 253):
            if inside:
                angle = -1.18 + 2.46 * t
                ray = np.array((np.sin(angle), -np.cos(angle), 0))
                origin = center
            else:
                origin = (0.32 + 0.55 * t, -1.1, 0)
                ray = np.array((0, 1, 0))
            hit, _, i, _ = cast(origin, ray)
            assert hit is not None
            tri = faces[i]
            side = ray[[1, 0, 2]] * (1, -1, 0)
            flat = np.column_stack((points[tri] @ side, points[tri, 2], np.ones(3)))
            weights = np.linalg.solve(flat.T, (np.array(hit) @ side, hit.z, 1))
            assert weights.min() >= -1e-3, weights
            n = weights @ batch[tri, 3:6]
            normals.append(n / np.linalg.norm(n))
            if batch.shape[1] == 8:
                path.append(weights @ batch[tri, 6:])
        if path:
            delta = np.diff(np.array(path), axis=0)
            step = delta[:, 0] * (-1 if inside else 1)
            assert np.all((step > 0) & (step < 0.004))
            assert np.ptp(np.array(path)[:, 1]) < 0.0001
        cos = np.sum(np.array(normals[1:]) * np.array(normals[:-1]), axis=1)
        angles = np.degrees(np.arccos(np.clip(cos, -1, 1)))
        result["inner" if inside else "outer"] = round(float(angles.max()), 6)
    return result


def check_charts(targets):
    dg = bpy.context.evaluated_depsgraph_get()
    for ob in targets:
        ev = ob.evaluated_get(dg)
        mesh = ev.data
        pos = np.array([ev.matrix_world @ v.co for v in mesh.vertices])
        candidates = charts(ob, pos[[loop.vertex_index for loop in mesh.loops]])
        uv = np.array([item.uv for item in mesh.uv_layers[UV].data], float)
        uv[:, 1] = 1 - uv[:, 1]
        chart = np.linalg.norm(candidates - uv[:, None, :], axis=2).argmin(axis=1)
        if ob.name == GUARD:
            # All three periodic candidates refer to the same perimeter strip.
            chart = np.minimum(chart, 2)
            regions = ((0, 0, 512, 264), (512, 0, 512, 264), (0, 872, 1024, 152))
        else:
            regions = ((692, 650, 60, 222), (752, 650, 272, 222), (0, 780, 470, 92), panel_for(ob)[-1])
        tri = np.array([tuple(t.loops) for t in mesh.loop_triangles])
        assert not np.any(np.ptp(chart[tri], axis=1)), ob.name
        a, b, c = uv[tri].transpose(1, 0, 2)
        assert np.all((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) !=
                      (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])), ob.name
        for index in set(chart):
            x, y, w, h = regions[index]
            xy = uv[chart == index] * SIZE
            assert np.all(xy.min(axis=0) >= (x + 5, y + 5)), (ob.name, index, xy.min(axis=0))
            assert np.all(xy.max(axis=0) <= (x + w - 5, y + h - 5)), (ob.name, index, xy.max(axis=0))


def face_details(parts):
    """Check the projections of the eight individual strokes against the exported pad."""
    pad = parts[PAD][:, :3]
    surface = pad[:, 2].min()
    cast = tree(pad).ray_cast
    # Split only in empty bands between triangles. Vertex spacing changes with bevel quality.
    tris = parts[BARS][:, :3].reshape(-1, 3, 3)
    tris = tris[tris[:, :, 1].min(axis=1).argsort()]
    top = np.maximum.accumulate(tris[:, :, 1].max(axis=1))
    cuts = np.flatnonzero(tris[1:, :, 1].min(axis=1) > top[:-1]) + 1
    strokes = np.split(tris, cuts)
    assert len(strokes) == 8
    checked = 0
    for faces in strokes:
        stroke = np.unique(faces.reshape(-1, 3), axis=0)
        checked += len(stroke)
        assert stroke[:, 2].min() < surface < stroke[:, 2].max()
        for x, y, _ in stroke:
            hit = cast((x, y, surface - 0.1), (0, 0, 1))[0]
            assert hit is not None and abs(hit.z - surface) < 1e-6, (x, y, hit)
    return {"raised_strokes": len(strokes), "vertices_projected_on_flat_pad": checked}


def contact_frames(data, blocks, poses, original, revised):
    """Compare both versions at every frame. Evaluate identical relative poses just once."""
    matrices = poses.reshape(len(poses), 22, 4, 4)
    result = {}
    for target, names in (("12_Bolt catch", (LEVER, CAP, TRIM)), ("04_Magazine", (GUARD, PAD, BARS))):
        mesh, = (m for m in data["meshes"] if m["name"] == target)
        xyz = np.vstack([read_batch(data, blocks, p, ("POSITION",)) for p in mesh["primitives"]])
        neighbour = tree(xyz[:, [0, 2, 1]] * (1, -1, 1))
        relative = np.linalg.inv(matrices[:, int(target[:2]) - 1]) @ matrices[:, 2]
        unique, counts = np.unique(relative, axis=0, return_counts=True)
        for name in names:
            totals = [0, 0]
            for transform, frames in zip(unique, counts, strict=True):
                touched = []
                for i, parts in enumerate((original, revised)):
                    p = parts[name][:, [0, 2, 1]] * (1, -1, 1)
                    points = p @ transform[:3, :3].T + transform[:3, 3]
                    touched.append(bool(neighbour.overlap(tree(points))))
                    totals[i] += int(frames) * touched[-1]
                # The concealed end of the bow already overlaps the magazine inside the well.
                if touched[1]:
                    assert name == GUARD and touched[0], (target, name)
            result[name] = {"against": target, "v21": totals[0], "v22": totals[1]}
    return result


def world_parts(parts, pivot):
    result = {}
    for name, values in parts.items():
        result[name] = values.astype(float).copy()
        result[name][:, :3] += pivot
    return result


def original_parts(data, blocks, bounds):
    mesh, = (m for m in data["meshes"] if m["name"] == GROUP)
    pivot = next(n["translation"] for n in data["nodes"] if n["name"] == GROUP)
    parts, masks = {}, {}
    for p in mesh["primitives"]:
        material = data["materials"][p["material"]]["name"]
        if material not in SOURCES:
            continue
        old = read_batch(data, blocks, p, ("POSITION", "NORMAL"))
        selection = separate(old[:, :3], pivot, bounds, SOURCES[material])
        for name, mask in selection.items():
            # Each old piece occupied its own consecutive run within a larger material batch.
            ids = np.flatnonzero(mask)
            assert len(ids) == ids[-1] - ids[0] + 1
            parts[name] = old.reshape(-1, 3, 6)[mask].reshape(-1, 6).astype(float)
        masks[material] = ~np.logical_or.reduce(list(selection.values()))
    assert len(parts) == 7 and len(masks) == 4
    return parts, masks, pivot


def verify_surface(data, blocks, targets, pivot):
    """Compare all exported corners against the active Blender detail level."""
    mesh, = (m for m in data["meshes"] if m["name"] == GROUP)
    p = mesh["primitives"][-1]
    assert data["materials"][p["material"]]["name"] == FINISH and p["extras"] == {"artZone": "lower"}
    emitted = read_batch(data, blocks, p, ("POSITION", "NORMAL", "TEXCOORD_0"))
    xyz = emitted[:, :3].astype(float).reshape(-1, 3, 3)
    cross = np.cross(xyz[:, 1] - xyz[:, 0], xyz[:, 2] - xyz[:, 0])
    normals = emitted[:, 3:6].reshape(-1, 3, 3).mean(axis=1)
    assert np.all(np.sum(cross * normals, axis=1) > 0)
    dg = bpy.context.evaluated_depsgraph_get()
    offset = 0
    parts = {}
    for ob in targets:
        expected = corners(ob, pivot, dg)
        actual = emitted[offset:offset + len(expected)]
        assert np.array_equal(expected, actual), ob.name
        check_piece(ob.name, actual[:, :3])
        parts[ob.name] = actual.astype(float)
        offset += len(actual)
    assert offset == len(emitted)
    return parts, len(xyz)


def compare_glb(path, targets, reference, poses, bounds):
    old, before = load_glb(MODELS / path.name.replace("_22", "_21"))
    new, after = load_glb(path)
    original, masks, pivot = original_parts(old, before, bounds)
    for key in ("scene", "scenes", "animations", "extensionsUsed"):
        assert old[key] == new[key]
    for key in ("images", "textures", "materials"):
        assert old[key] == new[key][:len(old[key])]
    for image in old["images"]:
        assert before[image["bufferView"]] == after[image["bufferView"]]
    for a, b in zip(old["nodes"], new["nodes"], strict=True):
        if a["name"] == "CSAW":
            a["extras"]["purpose"] = b["extras"]["purpose"]
        assert a == b

    unchanged = kept = 0
    replaced, preserved = set(), set()
    for a, b in zip(old["meshes"], new["meshes"], strict=True):
        if a["name"] != GROUP:
            assert a == b
            unchanged += len(a["primitives"])
            continue
        assert {**a, "primitives": b["primitives"]} == b
        assert a["primitives"] == b["primitives"][:-1]
        for p in a["primitives"]:
            mat = old["materials"][p["material"]]["name"]
            streams = {p["indices"], *p["attributes"].values()}
            if mat not in masks:
                preserved.update(streams)
                unchanged += 1
                continue
            keys = tuple(p["attributes"])
            prev = read_batch(old, before, p, keys)
            current = read_batch(new, after, p, keys)
            retained = prev[np.repeat(masks[mat], 3)]
            assert retained.tobytes() == current.tobytes(), mat
            kept += len(current) // 3
            replaced.update(streams)
    assert preserved.isdisjoint(replaced) and unchanged == 196
    for i, acc in enumerate(old["accessors"]):
        if i not in replaced:
            assert acc == new["accessors"][i]
            view = acc["bufferView"]
            assert before[view] == after[view]
    revised, count = verify_surface(new, after, targets, pivot)
    previous = sweep(world_parts(original, pivot)[GUARD])
    world = world_parts(revised, pivot)
    current = sweep(world[GUARD])
    assert max(current.values()) < 2 and all(current[k] < previous[k] for k in current)
    return {"unchanged_meshes": len(old["meshes"]) - 1, "unchanged_primitives": unchanged,
            "split_primitives": len(masks), "retained_triangles_in_split_primitives": kept,
            "new_primitives": 1, "checked_pieces": len(revised),
            "v21_triangles": sum(len(v) // 3 for v in original.values()), "checked_triangles": count,
            "zero_area": 0, "opposed_mean_normals": 0, "nonmanifold_edges": 0, "self_intersections": 0,
            "cross_chart_triangles": 0, "pad": face_details(revised),
            "arc_samples_per_path": 253, "v21_max_angle_degrees": previous, "max_angle_degrees": current,
            "guard": guard_clearance(new, after, poses),
            "contact_frames": contact_frames(new, after, poses, original, revised),
            "profiles": profiles(reference, contours(world))}


def receiver_uvs():
    return {o.name: tuple(tuple(v.uv) for v in o.data.uv_layers["16 • Black metal"].data)
            for o in objects() if "16 • Black metal" in o.data.uv_layers}


def check_materials(targets, slots, new_slots):
    changed = {name for name in slots if slots[name] != new_slots[name]}
    assert changed == {ob.name for ob in targets} and len(changed) == 7
    for ob in targets:
        shader, = (n for n in ob.data.materials[0].node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        assert all(shader.inputs[k].is_linked for k in ("Base Color", "Metallic", "Roughness", "Normal"))
        assert ob.data.uv_layers.active.name == UV and ob.data.uv_layers[UV].active_render
        assert new_slots[ob.name] == (FINISH,)
    return changed


def main():
    if not bpy.app.background:
        raise RuntimeError("Use background Blender to avoid replacing the open document.")
    renders = ROOT / "renders"
    renders.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="review22-", dir=renders))
    proof = "--render" in sys.argv
    baseline, cuts, original, slots = snapshot(BASE)
    bounds = source_bounds()
    previous, _, pivot = original_parts(*load_glb(MODELS / "CSAW_21.glb"), bounds)
    masks = contours(world_parts(previous, pivot))
    uvs = receiver_uvs()
    wire = wire_shape()
    text = fonts()
    offsets = profile_offsets()
    if proof:
        proofs(out, "21")
    current, new_cuts, other, new_slots = snapshot(MODELS / "CSAW_22.blend")
    assert original.keys() == other.keys() and cuts == new_cuts and text == fonts()
    assert wire == wire_shape() and uvs == receiver_uvs()
    moved = {name for name, data in original.items() if data[2] != other[name][2]}
    assert moved == {CAP, LEVER, BARS}, moved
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
        "changed_material_slots": sorted(changed), "packed_png": check_images(30),
        "modules": len(current[0]), "cuts": len(cuts), "frames": len(current),
        "max_matrix_error": float(np.max(np.abs(current - baseline))), "reimport": {},
    }
    if proof:
        proofs(out, "22")
    variants = [("", 784454), ("_Lite", 430103)]
    for suffix, count in variants:
        path = MODELS / f"CSAW_22{suffix}.glb"
        assert verify_model(path) == count
        if suffix:
            lite_segments(targets)
        check_charts(targets)
        report = compare_glb(path, targets, masks, baseline, bounds)
        result["reimport"][path.name] = report
    for suffix, count in variants:
        path = MODELS / f"CSAW_22{suffix}.glb"
        report = result["reimport"][path.name]
        report.update(reimport(path, count, baseline, expected_images=30))
        report["compact"] = check_compact(offsets)
        if proof:
            render(out, "22-lite" if suffix else "22-full", imported=True, shots=CLOSE, base=BASE)
    report = json.dumps(result, ensure_ascii=False, indent=2)
    (out / "checks22.json").write_text(report + "\n", encoding="utf-8", newline="\n")
    print(report, "\nVerified", out)


if __name__ == "__main__":
    main()
