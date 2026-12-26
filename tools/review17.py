"""Review V17 against V16, test both GLBs and optionally render same-light pairs in Blender."""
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
from finish17 import INSET, MAG, PAD, SHELL, STOCK, charts
from review14 import check_images, render, snapshot
from review16 import check_piece, read_batch, reimport, zero_area
from stock17 import LOOKS, MODELS, UV, corners, label_streams, lite_segments, module, objects

BASE = MODELS / "CSAW_16.blend"
DETAILS = [
    ("stock", (2.898, 0, -0.487), (0.52, 1, 0.255), 2.625, 1760, 1280),
    ("heel", (3.866, 0, -0.501), (1, -0.34, 0.073), 1.685, 1056, 1664),
    ("magazine", (-0.085, 0, -1.307), (-0.54, 1, -0.23), 1.58, 1200, 1664),
]
REVERSE = [
    ("stock-back", (3.052, 0, -0.125), (-0.6, -1, 0.92), 2.35, 1760, 1280),
    ("heel-back", (3.965, 0, -0.080), (1, 0.57, 0.34), 0.87, 1056, 1664),
    ("magazine-back", (-0.09, 0, -1.32), (0.24, -1, 0.14), 1.51, 1200, 1664),
]
POSES = [
    (122, ("stock-pose", (0.46, -0.628, -0.525), (-0.32, -1, 0.7), 2.79, 1760, 1280)),
    (109, ("heel-pose", (3.047, -1.982, -0.51), (0.98, -0.75, 0.21), 1.714, 1056, 1664)),
    (396, ("magazine-pose", (-0.229, -0.023, -2.264), (0.48, -1, -0.38), 1.765, 1200, 1664)),
]
OVERVIEW = ("overview", (0, 0, -0.415), (0.33, 1, 0.24), 8.82, 2304, 1024)


def isolated(out, version, side=False, imported=False):
    """Frame the whole silhouette without cropping adjacent parts. Never save these visibility changes."""
    scene = bpy.context.scene
    visible = [ob for ob in scene.objects if ob.type in {"MESH", "FONT", "CURVE"} and not ob.hide_render]
    shots = [(name + "-side", *view) for name, *view in DETAILS] if side else DETAILS
    try:
        for group, views in [(STOCK, shots[:2]), (MAG, shots[2:])]:
            for ob in visible:
                ob.hide_render = module(ob) != group
            assert any(not ob.hide_render for ob in visible)
            render(out, version, imported=imported and group == STOCK, shots=views, base=BASE)
    finally:
        for ob in visible:
            ob.hide_render = False


def studio_proofs(out, version):
    scene = bpy.context.scene
    isolated(out, version)
    render(out, version, shots=REVERSE + ([OVERVIEW] if version == "17" else []))
    for frame, shot in POSES:
        scene.frame_set(frame)
        render(out, version, shots=[shot])
    scene.frame_set(1)
    turn = Matrix.Rotation(math.radians(26), 4, "Z") @ Matrix.Rotation(math.radians(-23), 4, "X")
    for lamp in scene.objects:
        if lamp.type == "LIGHT":
            assert lamp.parent is None
            lamp.matrix_world = turn @ Matrix.LocRotScale(lamp.location, lamp.rotation_euler, lamp.scale)
    bpy.context.view_layer.update()
    isolated(out, version, side=True)


PROFILES = {
    "cheek": (("CTR • continuous cheek",), "side", (2.06, -0.18), (1536, 352)),
    "web": (("CTR • open triangle",), "side", (2.06, -1.26), (1568, 1008)),
    "heel": ((PAD,), "end", (-0.24, -1.26), (384, 1216)),
    "magazine": ((SHELL, "Floorplate", "Floorplate • lip"), "side", (-0.52, -2.02), (704, 1152)),
}


def profiles(groups=PROFILES):
    """Orthographic coverage of large contours, slot openings and the projecting heel."""
    dg = bpy.context.evaluated_depsgraph_get()
    masks = {}
    for name, (parts, view, (u0, v0), (width, height)) in groups.items():
        vertices, faces = [], []
        for part in parts:
            ev = bpy.data.objects[part].evaluated_get(dg)
            mesh = ev.data
            base = len(vertices)
            vertices.extend(ev.matrix_world @ v.co for v in mesh.vertices)
            faces.extend(tuple(base + i for i in t.vertices) for t in mesh.loop_triangles)
        hit = BVHTree.FromPolygons(vertices, faces, all_triangles=True).ray_cast
        uu = [u0 + (i + 0.5) / 800 for i in range(width)]
        vv = [v0 + (i + 0.5) / 800 for i in range(height)]
        if view == "end":
            samples = (hit((4.5, u, v), (-1, 0, 0), 1)[2] is not None for v in vv for u in uu)
        else:
            samples = (hit((u, 0.5, v), (0, -1, 0), 1)[2] is not None for v in vv for u in uu)
        masks[name] = np.fromiter(samples, bool, count=width * height)
    return masks


def window_depth(ob, dg, scale=720):
    ev = ob.evaluated_get(dg)
    vertices = [ev.matrix_world @ v.co for v in ev.data.vertices]
    faces = [tuple(t.vertices) for t in ev.data.loop_triangles]
    hit = BVHTree.FromPolygons(vertices, faces, all_triangles=True).ray_cast
    uu = [(i + 0.5) / scale - 0.16 for i in range(round(0.32 * scale))]
    vv = [(i + 0.5) / scale - 1.20 for i in range(round(1.4 * scale))]
    return np.fromiter((hit((4.5, u, v), (-1, 0, 0), 1)[3] or 1 for v in vv for u in uu),
                       np.float32, count=len(uu) * len(vv)).reshape(len(vv), len(uu))


def visible_heel():
    dg = bpy.context.evaluated_depsgraph_get()
    return window_depth(bpy.data.objects[INSET], dg) < window_depth(bpy.data.objects[PAD], dg)


def check_profiles(reference, heel):
    results = {}
    for name, mask in profiles().items():
        old = reference[name]
        changed = int(np.count_nonzero(mask != old))
        assert changed < old.sum() * 0.001, (name, changed)
        results[name] = {"samples": old.size, "v16_hits": int(old.sum()),
                         "hits": int(mask.sum()), "changed_samples": changed}
    # Catch local break-through on the two shallow top panels, including in the Lite mesh.
    mask = visible_heel()
    changed = mask != heel
    interior = heel.copy()
    for axis in (0, 1):
        interior &= np.roll(heel, 1, axis) & np.roll(heel, -1, axis)
    assert changed.sum() < 50 and not np.any(interior & changed)
    results["heel_inset_vs_full"] = {"samples": mask.size, "changed_samples": int(changed.sum()),
                                    "lost_interior_samples": int(np.count_nonzero(interior & changed))}
    return results


def profile_offsets():
    """Measure the existing driver, including its intermediate display pose."""
    group = bpy.data.objects[STOCK]
    ctr = bpy.data.objects["07A • CTR | profile"]
    assert group["CTR profile"] == 1
    values = []
    for weight in (0, 0.5, 1, 0):
        group["CTR profile"] = 1.0 - weight
        group.update_tag()
        bpy.context.view_layer.update()
        values.append(tuple(ctr.matrix_local.translation))
    assert values[0] == values[-1] == (0, 0, 0)
    return np.array(values[:3])


def check_charts(targets):
    """Each evaluated triangle must lie in one chart, even where a curved strip meets the side."""
    dg = bpy.context.evaluated_depsgraph_get()
    for ob in targets:
        ev = ob.evaluated_get(dg)
        mesh = ev.data
        pos = np.array([ev.matrix_world @ v.co for v in mesh.vertices])
        coords = charts(ob, pos[[loop.vertex_index for loop in mesh.loops]])
        uv = np.array([item.uv for item in mesh.uv_layers[UV].data])
        uv[:, 1] = 1 - uv[:, 1]
        loop_chart = np.linalg.norm(coords - uv[:, None, :], axis=2).argmin(axis=1)
        triangles = np.array([tuple(t.loops) for t in mesh.loop_triangles])
        ids = loop_chart[triangles]
        assert (ids.min(axis=1) == ids.max(axis=1)).all(), ob.name
        a, b, c = uv[triangles].transpose(1, 0, 2)
        assert np.all((b[:, 0]-a[:, 0])*(c[:, 1]-a[:, 1]) != (b[:, 1]-a[:, 1])*(c[:, 0]-a[:, 0])), ob.name


def check_corners(data, blocks, mesh, primitive, targets):
    name = mesh["name"]
    pivot = next(n["translation"] for n in data["nodes"] if n["name"] == name)
    finish = data["materials"][primitive["material"]]["name"]
    exported = read_batch(data, blocks, primitive, ("POSITION", "NORMAL", "TEXCOORD_0"))
    assert zero_area(exported[:, :3]) == 0, name
    points = exported[:, :3].reshape(-1, 3, 3).astype(float)
    cross = np.cross(points[:, 1] - points[:, 0], points[:, 2] - points[:, 0])
    normals = exported[:, 3:6].reshape(-1, 3, 3).mean(axis=1)
    assert np.all(np.sum(cross * normals, axis=1) > 0), name
    dg = bpy.context.evaluated_depsgraph_get()
    offset = 0
    checked = set()
    for ob in targets:
        if module(ob) != name or ob.data.materials[0].name != finish:
            continue
        expected = corners(ob, pivot, dg)
        actual = exported[offset:offset + len(expected)]
        assert np.array_equal(expected, actual), (ob.name, np.abs(expected - actual).max(axis=0))
        check_piece(ob.name, actual[:, :3])
        checked.add(ob.name)
        offset += len(actual)
    assert checked and offset == len(exported)
    return checked, offset // 3


def compare_glb(path, targets, lite):
    """Compare all retained geometry, scene data, old artwork and animation channels byte for byte."""
    old, before = load_glb(MODELS / path.name.replace("_17", "_16"))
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
    mark, indices = label_streams(new)
    if lite:
        full, full_blocks = load_glb(MODELS / "CSAW_16.glb")
        assert (mark, indices) == label_streams(full)
        for i in indices:
            assert new["accessors"][i] == full["accessors"][i]
            view = new["accessors"][i]["bufferView"]
            assert after[view] == full_blocks[view]
    changed, pieces, replaced, preserved = set(), set(), set(), set()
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
            if key in LOOKS:
                assert finish["name"] == LOOKS[key][0]
                assert p["indices"] == q["indices"]
                assert all(q["attributes"][k] == v for k, v in p["attributes"].items())
                for target in p.get("targets", []):
                    i = target["POSITION"]
                    assert old["accessors"][i]["min"] == new["accessors"][i]["min"]
                changed.add(key)
                replaced.update(streams)
                previous_zero += zero_area(read_batch(old, before, p, ("POSITION",)))
                checked, count = check_corners(new, after, b, q, targets)
                assert pieces.isdisjoint(checked)
                pieces.update(checked)
                triangles += count
            elif lite and q is mark:
                assert p == q and mat == finish
                replaced.update(streams)
            else:
                assert p == q and mat == finish
                preserved.update(streams)
                unchanged += 1
    assert changed == LOOKS.keys() and pieces == {o.name for o in targets}
    assert len(replaced) == 28 + 4 * lite and replaced.isdisjoint(preserved)
    for i, acc in enumerate(old["accessors"]):
        if i not in replaced:
            assert acc == new["accessors"][i]
            view = acc["bufferView"]
            assert before[view] == after[view]
    return {"unchanged_meshes": len(old["meshes"]) - 2, "unchanged_primitives": unchanged,
            "retextured_primitives": len(changed), "stock_label_matches_v16_full": True,
            "checked_pieces": len(pieces), "checked_triangles": triangles,
            "v16_zero_area": previous_zero, "v17_zero_area": 0, "opposed_mean_normals": 0,
            "nonmanifold_edges": 0, "self_intersections": 0, "cross_chart_triangles": 0}


def check_compact(offsets):
    """Sample the imported shape key. Compare the sliding section with the original driver."""
    stock = bpy.data.meshes[STOCK]
    ob = next(o for o in bpy.context.scene.objects if o.data == stock)
    key = stock.shape_keys.key_blocks["CTR Compact"]
    assert key.value == 0
    affected = np.zeros(len(stock.vertices), bool)
    for poly in stock.polygons:
        if stock.materials[poly.material_index].name.startswith("17 • CTR /"):
            affected[list(poly.vertices)] = True
    assert affected.any()
    base = np.array([v.co for v in stock.vertices])
    dg = bpy.context.evaluated_depsgraph_get()
    error = 0
    for weight, offset in zip((0, 0.5, 1), offsets, strict=True):
        key.value = weight
        bpy.context.view_layer.update()
        xyz = np.array([v.co for v in ob.evaluated_get(dg).data.vertices])
        error = max(error, float(np.max(np.abs((xyz - base)[affected] - offset))))
    key.value = 0
    bpy.context.view_layer.update()
    assert error < 1e-5, error
    return {"vertices_checked": int(affected.sum()), "weights": [0, 0.5, 1], "max_position_error": error}


def main():
    if not bpy.app.background:
        raise RuntimeError("Use background Blender to avoid replacing the open document.")
    renders = ROOT / "renders"
    renders.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="review17-", dir=renders))
    proof = "--render" in sys.argv
    baseline, cuts, original, slots = snapshot(BASE)
    masks = profiles()
    offsets = profile_offsets()
    if proof:
        studio_proofs(out, "16")
    current, new_cuts, other, new_slots = snapshot(MODELS / "CSAW_17.blend")
    assert original == other and cuts == new_cuts
    assert np.array_equal(current, baseline) and np.array_equal(offsets, profile_offsets())
    targets = objects()
    changed = {name for name in slots if slots[name] != new_slots[name]}
    assert len(changed) == 32 and changed == {ob.name for ob in targets}
    for ob in targets:
        assert ob.data.uv_layers.active.name == UV
        assert new_slots[ob.name] == (LOOKS[module(ob), slots[ob.name][0]][0],)
    result = {
        "blender": bpy.app.version_string, "objects": len(original),
        "unchanged_base_meshes": sum(v[0] == "MESH" for v in original.values()),
        "changed_material_slots": sorted(changed), "packed_png": check_images(15),
        "modules": len(current[0]), "cuts": len(cuts), "frames": len(current),
        "max_matrix_error": float(np.max(np.abs(current - baseline))), "reimport": {},
    }
    if proof:
        studio_proofs(out, "17")
    heel = visible_heel()
    variants = [("", 874670), ("_Lite", 435767)]
    for suffix, count in variants:
        path = MODELS / f"CSAW_17{suffix}.glb"
        assert verify_model(path) == count
        if suffix:
            lite_segments(targets)
        check_charts(targets)
        report = compare_glb(path, targets, bool(suffix))
        report["profiles"] = check_profiles(masks, heel)
        result["reimport"][path.name] = report
    for suffix, count in variants:
        path = MODELS / f"CSAW_17{suffix}.glb"
        report = result["reimport"][path.name]
        report.update(reimport(path, count, baseline, expected_images=15))
        report["compact"] = check_compact(offsets)
        if proof:
            isolated(out, "17-lite" if suffix else "17-full", imported=True)
    report = json.dumps(result, ensure_ascii=False, indent=2)
    (out / "checks17.json").write_text(report + "\n", encoding="utf-8", newline="\n")
    print(report, "\nVerified", out)


if __name__ == "__main__":
    main()
