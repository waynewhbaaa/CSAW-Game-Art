"""Compare the V25 artwork with V24, reimport both glTF variants and optionally render the review set."""
import json
import math
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Matrix

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from artwork import load_glb
from check import verify_model
from assist25 import (BASE, LOOKS, MODELS, PARTS, REPLACE, SHARED, corners, lite_segments,
                      objects, shared_bounds)
from contour22 import separate
from finish25 import RADIAL, SIZE, UPPER, UV, charts, export_uv, radial, spot_basis
from review14 import check_images, render, snapshot
from review16 import check_piece, read_batch, reimport, zero_area
from review17 import check_compact, profile_offsets
from review19 import fonts, wire_shape
from review21 import tree
from review24 import local, opposed

CLOSE = [
    ("cap", (1.179, 0.356, -0.014), (1, 0.844, 0.129), 0.257, 1600, 1200),
    ("stem", (1.092, 0.314, 0.003), (0.09, 1, 0.175), 0.417, 1848, 1056),
    ("fin", (0.746, 0.274, 0.073), (-0.605, 1, -0.162), 0.476, 1600, 1200),
    ("base", (0.885, 0.26, 0.045), (0.45, 1, 0.28), 0.861, 1848, 1056),
]
BACK = [
    ("cap-back", (1.19, 0.362, -0.017), (1, 0.407, -0.154), 0.222, 1600, 1200),
    ("stem-back", (1.112, 0.389, 0.0005), (-0.06, 1, 0.23), 0.133, 1848, 1056),
    ("fin-back", (0.722, 0.219, 0.017), (-0.24, 1, -0.79), 0.26, 1600, 1200),
    ("base-back", (0.855, 0.252, 0.046), (0.56, 1, -0.61), 0.858, 1848, 1056),
]
POSE = [
    (176, ("cap-pose", (1.091, 0.283, 0.007), (0.86, 1, -0.136), 0.456, 1600, 1200)),
    (185, ("stem-pose", (0.965, 0.265, -0.025), (0.746, 1, 0.766), 0.744, 1848, 1056)),
    (200, ("fin-pose", (0.692, 0.228, 0.049), (-0.875, 1, 0.518), 0.652, 1600, 1200)),
    (500, ("base-pose", (0.717, 0.241, 0.017), (0.264, 1, 0.421), 1.195, 1848, 1056)),
]
OVERVIEW = ("overview", (-0.16, 0, -0.415), (0.33, 1, 0.24), 8.82, 2304, 1024)


def proofs(out, version, imported=False):
    scene = bpy.context.scene
    if imported:
        render(out, version, imported=True, shots=CLOSE, base=BASE)
        return
    render(out, version, shots=CLOSE + BACK)
    if version == "25":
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


def check_charts(targets):
    dg = bpy.context.evaluated_depsgraph_get()
    for key, ob in targets.items():
        mesh = ob.evaluated_get(dg).data
        points = np.array([ob.matrix_world @ v.co for v in mesh.vertices])[[l.vertex_index for l in mesh.loops]]
        source = np.array([t.uv for t in mesh.uv_layers[UV].data])
        source[:, 1] = 1 - source[:, 1]
        tiles, options = charts(ob, points)
        ids = np.linalg.norm(options - source[:, None, :], axis=2).argmin(axis=1)
        # Three angular branches continue the same wrap through the cut.
        ids = np.array([tiles.index(tiles[j]) for j in ids])
        triangles = np.array([t.loops for t in mesh.loop_triangles])
        assert not np.any(np.ptp(ids[triangles], axis=1)), key
        for uv in (source, export_uv(ob, points, source)):
            a, b, c = uv[triangles].transpose(1, 0, 2)
            area = np.abs((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) - (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0]))
            assert np.min(area) * np.prod(SIZE) > 1e-5, key
            for tile in set(ids):
                x, y, w, h = tiles[tile]
                xy = uv[ids == tile] * SIZE
                assert np.all(xy.min(axis=0) >= [x + 7, y + 7]), key
                assert np.all(xy.max(axis=0) <= [x + w - 7, y + h - 7]), key


def old_uvs():
    return {(ob.name, layer.name): tuple(tuple(item.uv) for item in layer.data)
            for ob in bpy.data.objects[UPPER].children if ob.type == "MESH"
            for layer in ob.data.uv_layers if layer.name != UV}


def check_materials(targets, slots, new_slots):
    changed = {name for name in slots if slots[name] != new_slots[name]}
    assert changed == {ob.name for ob in targets.values()}
    for role, keys in PARTS.items():
        for key in keys:
            ob = targets[key]
            assert len(slots[ob.name]) == len(new_slots[ob.name])
            assert set(new_slots[ob.name]) == {LOOKS[role][0]}
            shader, = (n for n in ob.data.materials[0].node_tree.nodes if n.type == "BSDF_PRINCIPLED")
            assert all(shader.inputs[k].is_linked for k in ("Base Color", "Metallic", "Roughness", "Normal"))
            assert ob.data.uv_layers.active.name == UV and ob.data.uv_layers[UV].active_render
    return changed


def check_detail(parts, targets, pivot, lite, reference):
    """Compare sampled contacts and profiles in the actual GLB streams."""
    world = {k: local(values + pivot) for k, values in parts.items()}
    profiles = 0
    for key in sorted(RADIAL):
        p = np.unique(world[key], axis=0)
        s, _, _, _, r = radial(p)
        rings, counts = np.unique(np.column_stack((s, r)).round(4), axis=0, return_counts=True)
        if lite:
            prev, full = reference[key]
            assert np.array_equal(prev, rings) and np.array_equal(np.maximum(full // 2, 1), counts), key
        else:
            reference[key] = rings, counts
        profiles += len(rings)
    # Test both sides of the two circular details and their darker centres, including the bevels.
    angles, radius = np.meshgrid(np.arange(100) * np.pi / 50, np.linspace(0, 0.988, 22))
    for base, key in (("06A10", "06A11"), ("06A11", "06A12"), ("07F01", "07F03"), ("07F03", "07F04")):
        u, v, n = spot_basis(key)
        ob = targets[key]
        c = np.array(ob.matrix_world.translation)
        q = np.array([ob.matrix_world @ p.co for p in ob.data.vertices]) - c
        r = np.hypot(q @ u, q @ v).max()
        offsets = np.cos(angles.ravel())[:, None] * u + np.sin(angles.ravel())[:, None] * v
        samples = c + r * radius.ravel()[:, None] * offsets

        def face(piece, sign):
            cast = tree(world[piece]).ray_cast
            distances = np.array([cast(p + 0.024 * sign * n, -sign * n, 0.048)[3] for p in samples], float)
            assert np.isfinite(distances).all(), piece
            return sign * (0.024 - distances)

        surface = face(base, 1)
        assert np.all(face(key, -1) < surface) and np.all(face(key, 1) > surface), key

    # A thin backing edge used to project past the heel, visible from the end of the button.
    y, z = np.meshgrid(np.linspace(0.1575, 0.171, 31), np.linspace(-0.061, 0.089, 101))
    origins = np.column_stack((np.full(y.size, 1.1), y.ravel(), z.ravel()))

    def end_distances(key):
        cast = tree(world[key]).ray_cast
        return np.array([cast(p, (-1, 0, 0), 0.072)[3] for p in origins], float)

    assert np.all(end_distances("06A01") > end_distances("06A05"))
    return {"round_parts": len(RADIAL), "profile_steps": profiles,
            "stud_samples_per_layer": int(radius.size), "backing_samples": len(origins)}


MOVING = ("11_Charging handle", "13_Dust cover", "20_Port highlight", "21_Ejected prop")


def contact_frames(data, blocks, poses, positions):
    """Test the four nearby moving meshes against all twenty details in upper-receiver space."""
    matrices = poses.reshape(len(poses), 22, 4, 4)
    world_to_upper = np.linalg.inv(matrices[:, 1])
    obstacle = local(np.vstack(positions))
    fixed_tri = obstacle.reshape(-1, 3, 3)
    fixed_lo = fixed_tri.min(axis=1)
    fixed_hi = fixed_tri.max(axis=1)
    results = {}
    for name in MOVING:
        mesh, = (m for m in data["meshes"] if m["name"] == name)
        xyz = local(np.vstack([read_batch(data, blocks, p, ("POSITION",)) for p in mesh["primitives"]]))
        relative = world_to_upper @ matrices[:, int(name[:2]) - 1]
        unique, counts = np.unique(relative, axis=0, return_counts=True)
        total = 0
        for transform, frames in zip(unique, counts, strict=True):
            transformed = xyz @ transform[:3, :3].T + transform[:3, 3]
            nearby = ((fixed_lo <= transformed.max(axis=0) + 1e-6) &
                      (fixed_hi >= transformed.min(axis=0) - 1e-6)).all(axis=1)
            if not nearby.any():
                continue
            lo = fixed_lo[nearby].min(axis=0) - 1e-6
            hi = fixed_hi[nearby].max(axis=0) + 1e-6
            moving_tri = transformed.reshape(-1, 3, 3)
            near = ((moving_tri.min(axis=1) <= hi) & (moving_tri.max(axis=1) >= lo)).all(axis=1)
            if not near.any():
                continue
            source, target = moving_tri[near], fixed_tri[nearby]
            pairs = tree(source.reshape(-1, 3)).overlap(tree(target.reshape(-1, 3)))
            if not pairs:
                continue
            total += int(frames)
        results[name] = total
    return results


def check_subframes(path):
    """Sample interpolated module transforms after import, in addition to the baked integer frames."""
    scene = bpy.context.scene
    modules = sorted(bpy.data.objects["CSAW"].children, key=lambda ob: ob.name)
    assert [ob["moduleIndex"] for ob in modules] == list(range(1, 23))
    poses = np.broadcast_to(np.eye(4), (551 * 3, 22, 4, 4)).copy()
    assert scene.frame_current == 0
    for frame in range(551):
        for index, frac in enumerate((0.25, 0.5, 0.75)):
            scene.frame_set(frame, subframe=frac)
            for j in (1, 10, 12, 19, 20):
                poses[3 * frame + index, j] = modules[j].matrix_world
    scene.frame_set(0)
    data, blocks = load_glb(path)
    upper, = (m for m in data["meshes"] if m["name"] == UPPER)
    names = {look[0] for look in LOOKS.values()}
    positions = [read_batch(data, blocks, p, ("POSITION",)) for p in upper["primitives"]
                 if data["materials"][p["material"]]["name"] in names]
    assert len(positions) == len(names)
    hits = contact_frames(data, blocks, poses, positions)
    assert not any(hits.values()), hits
    return {"samples": len(poses), "contact_frames": hits}


def compare_glb(path, targets, poses, bounds, reference):
    """Compare all retained geometry, scene data, old artwork and animation channels byte for byte."""
    old, before = load_glb(MODELS / path.name.replace("_25", "_24"))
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
    dg = bpy.context.evaluated_depsgraph_get()
    pivot, = (n["translation"] for n in new["nodes"] if n["name"] == UPPER)
    lite = "_Lite" in path.name
    parts = {}
    previous = []
    preserved, replaced = set(), set()
    unchanged = retained = 0
    keys = ("POSITION", "NORMAL")
    by_name = {v[0]: role for role, v in LOOKS.items()}

    def verify_surface(p):
        role = by_name.pop(new["materials"][p["material"]]["name"])
        values = read_batch(new, after, p, (*keys, "TEXCOORD_0", "TANGENT"))
        assert not opposed(values.astype(float)) and not zero_area(values[:, :3]), role
        start = 0
        for key in PARTS[role]:
            expected = corners(targets[key], pivot, dg)
            actual = values[start:start + len(expected)]
            assert key not in parts and np.array_equal(actual[:, :8], expected), key
            parts[key] = actual[:, :3]
            check_piece(key, parts[key])
            start += len(expected)
        assert start == len(values)

    for a, b in zip(old["meshes"], new["meshes"], strict=True):
        upper = a["name"] == UPPER
        extra = len(LOOKS) - len(REPLACE) if upper else 0
        assert {**a, "primitives": b["primitives"]} == b
        assert len(b["primitives"]) == len(a["primitives"]) + extra
        for p, q in zip(a["primitives"], b["primitives"][:len(a["primitives"])], strict=True):
            mat = old["materials"][p["material"]]
            finish = new["materials"][q["material"]]
            name = mat["name"]
            streams = {p["indices"], *p["attributes"].values()}
            for target in p.get("targets", []):
                streams.update(target.values())
            if upper and name in SHARED:
                assert p == q and mat == finish and "targets" not in p
                replaced.update(streams)
                attrs = tuple(p["attributes"])
                values = read_batch(old, before, p, attrs)
                source = read_batch(old, before, p, keys)
                group, count = SHARED[name]
                selection = separate(source[:, :3], pivot, bounds, group)
                mask = np.logical_or.reduce(list(selection.values()))
                assert mask.sum() == count
                previous.append(source[np.repeat(mask, 3)])
                current = read_batch(new, after, q, attrs)
                assert current.tobytes() == values[np.repeat(~mask, 3)].tobytes()
                retained += len(current) // 3
            elif upper and name in REPLACE:
                assert "targets" not in p and {**p, "attributes": q["attributes"]} == q
                assert all(q["attributes"][k] == v for k, v in p["attributes"].items())
                assert finish["name"] == LOOKS[REPLACE[name]][0]
                replaced.update(streams)
                previous.append(read_batch(old, before, p, keys))
                verify_surface(q)
            else:
                assert p == q and mat == finish
                preserved.update(streams)
                unchanged += 1
        for q in b["primitives"][len(a["primitives"]):]:
            verify_surface(q)
    assert not by_name and parts.keys() == targets.keys()
    assert replaced.isdisjoint(preserved) and unchanged == 194
    assert retained == (9696 if lite else 16884), retained
    for i, acc in enumerate(old["accessors"]):
        if i not in replaced:
            assert acc == new["accessors"][i]
            view = acc["bufferView"]
            assert before[view] == after[view]
    before_rows = np.vstack(previous)
    checked = sum(map(len, parts.values())) // 3
    assert len(before_rows) // 3 == 25672 and checked == (14764 if lite else 26660)
    before_hits = contact_frames(old, before, poses, [before_rows[:, :3]])
    after_hits = contact_frames(new, after, poses, list(parts.values()))
    assert before_hits == after_hits and not any(after_hits.values()), (before_hits, after_hits)
    return {"unchanged_meshes": len(old["meshes"]) - 1, "unchanged_primitives": unchanged,
            "retained_triangles_in_split_primitives": retained, "retextured_primitives": len(LOOKS),
            "checked_pieces": len(parts), "v24_triangles": len(before_rows) // 3, "checked_triangles": checked,
            "zero_area": 0, "v24_opposed_mean_normals": opposed(before_rows.astype(float)),
            "opposed_mean_normals": 0, "nonmanifold_edges": 0, "self_intersections": 0,
            "cross_chart_triangles": 0, "detail": check_detail(parts, targets, pivot, lite, reference),
            "v24_contact_frames": before_hits, "contact_frames": after_hits}


def main():
    if not bpy.app.background:
        raise RuntimeError("Use background Blender to avoid replacing the open document.")
    renders = ROOT / "renders"
    renders.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="review25-", dir=renders))
    proof = "--render" in sys.argv
    baseline, cuts, original, slots = snapshot(BASE)
    bounds = shared_bounds(objects())
    uvs = old_uvs()
    wire = wire_shape()
    text = fonts()
    offsets = profile_offsets()
    if proof:
        proofs(out, "24")
    current, new_cuts, other, new_slots = snapshot(MODELS / "CSAW_25.blend")
    assert original.keys() == other.keys() and cuts == new_cuts and text == fonts()
    assert wire == wire_shape() and uvs == old_uvs()
    moved = {name for name, data in original.items() if data[2] != other[name][2]}
    targets = objects()
    expected = {"06A01", "06A11", "06A12"}
    assert moved == {targets[key].name for key in expected}
    for name, data in original.items():
        assert data[:2] == other[name][:2] and data[3] == other[name][3], name
    assert np.array_equal(current, baseline) and np.array_equal(offsets, profile_offsets())
    changed = check_materials(targets, slots, new_slots)
    result = {
        "blender": bpy.app.version_string, "objects": len(original),
        "unchanged_base_meshes": sum(v[0] == "MESH" for v in original.values()),
        "unchanged_text": len(text), "unchanged_bezier_points": len(wire),
        "adjusted_local_transforms": sorted(moved),
        "changed_material_slots": sorted(changed), "packed_png": check_images(39),
        "modules": len(current[0]), "cuts": len(cuts), "frames": len(current),
        "max_matrix_error": float(np.max(np.abs(current - baseline))), "reimport": {},
    }
    if proof:
        proofs(out, "25")
    reference = {}
    variants = [("", 779418), ("_Lite", 376669)]
    for suffix, count in variants:
        path = MODELS / f"CSAW_25{suffix}.glb"
        assert verify_model(path) == count
        if suffix:
            lite_segments(targets)
        check_charts(targets)
        report = compare_glb(path, targets, baseline, bounds, reference)
        result["reimport"][path.name] = report
    for suffix, count in variants:
        path = MODELS / f"CSAW_25{suffix}.glb"
        report = result["reimport"][path.name]
        report.update(reimport(path, count, baseline, expected_images=39))
        report["compact"] = check_compact(offsets)
        if proof:
            proofs(out, "25-lite" if suffix else "25-full", imported=True)
        report["subframes"] = check_subframes(path)
    report = json.dumps(result, ensure_ascii=False, indent=2)
    (out / "checks25.json").write_text(report + "\n", encoding="utf-8", newline="\n")
    print(report, "\nVerified", out)


if __name__ == "__main__":
    main()
