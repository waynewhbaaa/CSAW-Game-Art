"""Compare the V18 artwork with V17, reimport both glTF variants and optionally render the review set."""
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
from finish18 import CAN, OPTIC, SHELL, charts
from optics18 import (ALPHA, DETAILS, ETCH, LOOKS, MODELS, PLAIN, STUD, UV, corners, lite_segments,
                      objects, plain_corners)
from review14 import check_images, render, snapshot
from review16 import check_piece, read_batch, reimport, zero_area
from review17 import check_compact, profile_offsets, profiles

BASE = MODELS / "CSAW_17.blend"
NEAR = [
    ("optic", (0.004, 0.013, 0.635), (-0.93, 1, 0.335), 1.082, 1792, 1344),
    ("lens", (-0.293, 0, 0.73), (-1, 0.208, 0.166), 0.525, 1600, 1200),
    ("can", (-3.57, 0, 0.02), (-0.65, -1, 0.40), 1.71, 1984, 1116),
    ("rim", (-4.141, 0, 0), (-1, 0.81, 0.335), 0.762, 1600, 1200),
]
BACK = [
    ("optic-back", (0.005, 0.01, 0.626), (0.75, -1, 0.27), 1.093, 1792, 1344),
    ("lens-back", (0.282, 0, 0.722), (1, -0.44, 0.23), 0.532, 1600, 1200),
    ("can-back", (-3.545, 0, 0.012), (0.39, 1, 0.25), 1.794, 1984, 1116),
    ("rim-back", (-2.94, -0.015, 0.035), (-0.39, -1, 0.56), 0.747, 1600, 1200),
]
POSE = [
    (260, ("optic-pose", (0.102, 0, 0.555), (-0.56, -1, 0.425), 1.459, 1792, 1344)),
    (525, ("lens-pose", (0.121, 0, 0.72), (1, 0.335, 0.125), 0.631, 1600, 1200)),
    (260, ("can-pose", (-3.219, 0, 0.135), (-0.46, -1, 0.37), 2.49, 1984, 1116)),
    (525, ("rim-pose", (-2.775, 0, 0.036), (-0.57, -1, 0.692), 1.027, 1600, 1200)),
]
OVERVIEW = ("overview", (0, 0, -0.415), (0.33, 1, 0.24), 8.82, 2304, 1024)


def isolated(out, version, views, imported=False):
    scene = bpy.context.scene
    visible = [o for o in scene.objects if o.type in {"MESH", "FONT", "CURVE"} and not o.hide_render]
    try:
        for group, subset in [(OPTIC, views[:2]), (CAN, views[2:])]:
            for ob in visible:
                ob.hide_render = ob.name != group and (not ob.parent or ob.parent.name != group)
            assert any(not ob.hide_render for ob in visible)
            render(out, version, imported=imported and group == OPTIC, shots=subset, base=BASE)
    finally:
        for ob in visible:
            ob.hide_render = False


def proofs(out, version):
    scene = bpy.context.scene
    isolated(out, version, NEAR)
    isolated(out, version, BACK)
    if version == "18":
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
    isolated(out, version, [(name + "-side", *view) for name, *view in NEAR])


def coverage(targets):
    """Sample the complete side contours of both assemblies, excluding the editable lettering."""
    def parts(group):
        return [ob.name for ob in targets if ob.type == "MESH" and ob.parent.name == group]

    return profiles({"optic": (parts(OPTIC), "side", (-0.45, 0.31), (736, 544)),
                     "suppressor": (parts(CAN), "side", (-4.4, -0.235), (1344, 400))})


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
        if ob.name == SHELL:
            # The three wrap candidates are copies of the same continuous strip.
            chart = np.minimum(chart, 1)
            lateral = tri[chart[tri[:, 0]] == 1]
            assert np.ptp(uv[lateral, 1], axis=1).max() < 0.04
        assert not np.any(np.ptp(chart[tri], axis=1)), ob.name
        a, b, c = uv[tri].transpose(1, 0, 2)
        assert np.all((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) !=
                      (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])), ob.name


def lettering(parts):
    """Measure clearance at every letter vertex, edge midpoint and centroid on both sides."""
    shell = parts[SHELL].reshape(-1, 3)
    faces = np.arange(len(shell)).reshape(-1, 3)
    hit = BVHTree.FromPolygons(shell, faces, all_triangles=True).ray_cast
    distances = []
    for name, position in parts.items():
        if not name.startswith("Mark • "):
            continue
        tri = position.reshape(-1, 3, 3)
        vertices = np.unique(tri.reshape(-1, 3), axis=0)
        mid = (tri + np.roll(tri, 1, axis=1)) * 0.5
        samples = np.vstack((vertices, np.unique(mid.reshape(-1, 3), axis=0), tri.mean(axis=1)))
        # glTF node space has Z along the local viewing direction for the two labels.
        sign = np.sign(samples[0, 2])
        for x, y, z in samples:
            surface = hit((x, y, sign * 0.3), (0, 0, -sign), 0.3)[0]
            assert surface is not None, name
            distances.append(sign * (z - surface[2]))
    assert len(parts) == 5 and distances
    assert 0 < min(distances) <= max(distances) < 0.0004, (min(distances), max(distances))
    return {"samples": len(distances), "hidden": 0, "max_gap_scene_units": float(max(distances))}


def verify_corners(data, blocks, group, primitive, key, targets, can):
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
        if ob.type == "MESH":
            check_piece(ob.name, actual[:, :3])
        if key == ETCH or ob.name == SHELL:
            can[ob.name] = actual[:, :3].astype(float)
        offset += len(actual)
        checked.add(ob.name)
    assert checked and offset == len(emitted)
    return checked, offset // 3



def compare_glb(path, targets):
    """Compare all retained geometry, scene data, old artwork and animation channels byte for byte."""
    old, before = load_glb(MODELS / path.name.replace("_18", "_17"))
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
    can = {}
    unchanged = triangles = previous_zero = 0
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
            if key in LOOKS or key in DETAILS:
                assert finish["name"] == (LOOKS | DETAILS)[key][0]
            else:
                assert mat == finish
            assert p["indices"] == q["indices"] and key not in changed
            assert all(q["attributes"][k] == v for k, v in p["attributes"].items())
            changed.add(key)
            replaced.update(streams)
            previous_zero += zero_area(read_batch(old, before, p, ("POSITION",)))
            checked, count = verify_corners(new, after, a["name"], q, key, targets, can)
            assert pieces.isdisjoint(checked)
            pieces.update(checked)
            triangles += count
    assert changed == LOOKS.keys() | PLAIN and pieces == {o.name for o in targets}
    assert replaced.isdisjoint(preserved) and unchanged == 177
    for i, acc in enumerate(old["accessors"]):
        if i not in replaced:
            assert acc == new["accessors"][i]
            view = acc["bufferView"]
            assert before[view] == after[view]
    return {"unchanged_meshes": len(old["meshes"]) - 2, "unchanged_primitives": unchanged,
            "retextured_primitives": len(LOOKS), "other_rebuilt_primitives": len(PLAIN),
            "checked_pieces": len(pieces), "checked_triangles": triangles,
            "v17_zero_area": previous_zero, "v18_zero_area": 0, "opposed_mean_normals": 0,
            "nonmanifold_edges": 0, "self_intersections": 0, "cross_chart_triangles": 0,
            "lettering": lettering(can)}


def check_profiles(masks, targets):
    result = {}
    for name, current in coverage(targets).items():
        old = masks[name]
        diff = int(np.count_nonzero(current != old))
        covered = int(old.sum())
        assert diff < covered * 0.001, (name, diff, covered)
        result[name] = {"sample_points": len(old), "covered_v17": covered, "changed": diff}
    return result


def fonts():
    return {ob.name: ob.data.body for ob in bpy.context.scene.objects if ob.type == "FONT"}


def check_materials(targets, slots, new_slots):
    """Verify the editable shader connections and the live label stacks in the saved project."""
    changed = {name for name in slots if slots[name] != new_slots[name]}
    looks = LOOKS | DETAILS
    assert changed == {ob.name for ob, key in targets.items() if key in looks}
    assert len(targets) == 132 and sum(o.type == "FONT" for o in targets) == 15
    assert sum(k in LOOKS for k in targets.values()) == 99
    assert sum(k == ETCH for k in targets.values()) == 4
    for ob, key in targets.items():
        if key in LOOKS:
            assert ob.data.uv_layers.active.name == UV
            shader, = (n for n in ob.data.materials[0].node_tree.nodes if n.type == "BSDF_PRINCIPLED")
            alpha = ALPHA if key[1] == "20 • Optical glass" else 1
            assert abs(shader.inputs["Alpha"].default_value - alpha) < 1e-6
            assert all(shader.inputs[k].is_linked for k in ("Base Color", "Metallic", "Roughness", "Normal"))
        if key == ETCH:
            assert ob.type == "FONT"
            assert [m.type for m in ob.modifiers][-3:] == ["SUBSURF", "SHRINKWRAP", "TRIANGULATE"]
            assert ob.modifiers[-2].target.name == SHELL
        if key in looks:
            assert new_slots[ob.name] == (looks[key][0],)
    return changed


def main():
    if not bpy.app.background:
        raise RuntimeError("Use background Blender to avoid replacing the open document.")
    renders = ROOT / "renders"
    renders.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="review18-", dir=renders))
    proof = "--render" in sys.argv
    baseline, cuts, original, slots = snapshot(BASE)
    masks = coverage(objects())
    text = fonts()
    offsets = profile_offsets()
    if proof:
        proofs(out, "17")
    current, new_cuts, other, new_slots = snapshot(MODELS / "CSAW_18.blend")
    assert original.keys() == other.keys() and cuts == new_cuts and text == fonts()
    moved = {name for name, data in original.items() if data[2] != other[name][2]}
    assert moved == STUD | {name for name in original if name.startswith("R4 • printed alert")}, moved
    for name, data in original.items():
        assert data[:2] == other[name][:2] and data[3] == other[name][3], name
    assert np.array_equal(current, baseline) and np.array_equal(offsets, profile_offsets())
    targets = objects()
    changed = check_materials(targets, slots, new_slots)
    result = {
        "blender": bpy.app.version_string, "objects": len(original),
        "unchanged_base_meshes": sum(v[0] == "MESH" for v in original.values()),
        "unchanged_text": len(text), "adjusted_local_transforms": sorted(moved),
        "changed_material_slots": sorted(changed), "packed_png": check_images(18),
        "modules": len(current[0]), "cuts": len(cuts), "frames": len(current),
        "max_matrix_error": float(np.max(np.abs(current - baseline))), "reimport": {},
    }
    if proof:
        proofs(out, "18")
    variants = [("", 791856), ("_Lite", 431973)]
    for suffix, count in variants:
        path = MODELS / f"CSAW_18{suffix}.glb"
        assert verify_model(path) == count
        if suffix:
            lite_segments(targets)
        check_charts(targets)
        report = compare_glb(path, targets)
        report["profiles"] = check_profiles(masks, targets)
        result["reimport"][path.name] = report
    for suffix, count in variants:
        path = MODELS / f"CSAW_18{suffix}.glb"
        report = result["reimport"][path.name]
        report.update(reimport(path, count, baseline, expected_images=18))
        report["compact"] = check_compact(offsets)
        if proof:
            isolated(out, "18-lite" if suffix else "18-full", NEAR, imported=True)
    report = json.dumps(result, ensure_ascii=False, indent=2)
    (out / "checks18.json").write_text(report + "\n", encoding="utf-8", newline="\n")
    print(report, "\nVerified", out)


if __name__ == "__main__":
    main()
