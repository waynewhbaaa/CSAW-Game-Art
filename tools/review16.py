"""Verify the V16 Blender and GLB artwork. Optionally render the matching close-ups."""
import json
import math
import sys
import tempfile
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils import Matrix
from mathutils.bvhtree import BVHTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from artwork import load_glb
from check import verify_model
from metal16 import MODELS, MODULES, NEW, OLD, SHROUD, UV, corners, lite_segments, objects
from review14 import check_images, poses, render, snapshot

BASE = MODELS / "CSAW_15.blend"
DETAILS = [
    ("receiver", (0.515, 0, -0.232), (0.36, 1, 0.24), 2.55, 1848, 1120),
    ("guard", (-1.69, 0, 0.07), (-0.38, 1, 0.217), 2.23, 1848, 1120),
    ("junction", (-0.41, 0, -0.11), (-0.43, 1, 0.31), 2.59, 1848, 1120),
]
REVERSE = [
    ("receiver-back", (0.50, 0, -0.234), (-0.27, -1, 0.124), 2.58, 1848, 1120),
    ("guard-back", (-1.39, 0, 0.034), (0.73, -1, -0.22), 1.54, 1848, 1120),
    ("junction-back", (-0.43, 0, -0.10), (0.38, -1, 0.36), 2.43, 1848, 1120),
]
OVERVIEW = ("overview", (0, 0, -0.415), (0.33, 1, 0.24), 8.82, 2304, 1024)


def studio_proofs(out, version):
    shots = DETAILS + REVERSE
    if version == "16":
        shots.append(OVERVIEW)
    render(out, version, shots=shots)
    # The lights can be hidden in the viewport. Use their authored local poses,
    # not the identity matrix returned by the viewport depsgraph for hidden lamps.
    turn = Matrix.Rotation(math.radians(26), 4, "Z") @ Matrix.Rotation(math.radians(-23), 4, "X")
    for lamp in bpy.context.scene.objects:
        if lamp.type == "LIGHT":
            assert lamp.parent is None
            lamp.matrix_world = turn @ Matrix.LocRotScale(lamp.location, lamp.rotation_euler, lamp.scale)
    bpy.context.view_layer.update()
    side = [(name + "-side", *view) for name, *view in DETAILS]
    render(out, version, shots=side)


def silhouette():
    """Side-view shell coverage including openings, before any plane or bevel overlays."""
    dg = bpy.context.evaluated_depsgraph_get()
    shell = bpy.data.objects[SHROUD].evaluated_get(dg)
    mesh = shell.data
    verts = np.array([shell.matrix_world @ v.co for v in mesh.vertices])
    faces = [tuple(t.vertices) for t in mesh.loop_triangles]
    tree = BVHTree.FromPolygons(verts, faces, all_triangles=True)
    xx = -2.7 + (np.arange(1792) + 0.5) / 800
    zz = -0.34 + (np.arange(512) + 0.5) / 800
    hit = tree.ray_cast
    mask = np.fromiter((hit((x, 0.6, z), (0, -1, 0), 1.2)[2] is not None
                        for z in zz for x in xx), bool, count=len(xx) * len(zz))
    return mask, (verts.min(axis=0), verts.max(axis=0))


def check_piece(name, positions):
    """Rejoin UV/normal splits in the exported piece, without welding nearby corners."""
    points, ids = np.unique(positions, axis=0, return_inverse=True)
    faces = ids.reshape(-1, 3)
    mesh = bpy.data.meshes.new("CSAW topology review")
    bm = bmesh.new()
    try:
        mesh.from_pydata(points.tolist(), [], faces.tolist())
        bm.from_mesh(mesh)
        bm.faces.ensure_lookup_table()
        bm.faces.index_update()
        assert len(bm.faces) == len(faces), name
        assert all(e.is_manifold and e.is_contiguous for e in bm.edges), name
        assert bm.calc_volume(signed=True) > 0, name
        tree = BVHTree.FromBMesh(bm)
        for i, j in tree.overlap(tree):
            if i < j:
                assert set(bm.faces[i].verts).intersection(bm.faces[j].verts), (name, i, j)
    finally:
        bm.free()
        bpy.data.meshes.remove(mesh)


def read_batch(data, blocks, primitive, keys):
    """Read the tightly packed attributes in triangle corner order."""
    def array(i, fmt):
        acc = data["accessors"][i]
        assert acc["componentType"] == (5123 if fmt == "<u2" else 5126)
        assert not acc.get("byteOffset") and "byteStride" not in data["bufferViews"][acc["bufferView"]]
        return np.frombuffer(blocks[acc["bufferView"]], fmt).reshape(acc["count"], -1)
    indices = array(primitive["indices"], "<u2").ravel()
    return np.column_stack([array(primitive["attributes"][name], "<f4") for name in keys])[indices]


def zero_area(positions):
    tris = positions.astype(np.float64).reshape(-1, 3, 3)
    cross = np.cross(tris[:, 1] - tris[:, 0], tris[:, 2] - tris[:, 0])
    return int(np.count_nonzero(np.all(cross == 0, axis=1)))


def check_corners(data, blocks, mesh, primitive, targets):
    name = mesh["name"]
    pivot = next(n["translation"] for n in data["nodes"] if n["name"] == name)
    finish = data["materials"][primitive["material"]]["name"]
    exported = read_batch(data, blocks, primitive, ("POSITION", "NORMAL", "TEXCOORD_0"))
    assert zero_area(exported[:, :3]) == 0, name
    dg = bpy.context.evaluated_depsgraph_get()
    offset = 0
    checked = set()
    for ob in targets:
        if ob.parent.name != name or ob.data.materials[0].name != finish:
            continue
        expected = corners(ob, pivot, dg)
        actual = exported[offset:offset + len(expected)]
        assert np.array_equal(expected, actual), (ob.name, np.abs(expected - actual).max(axis=0))
        check_piece(ob.name, actual[:, :3])
        checked.add(ob.name)
        offset += len(actual)
    assert checked and offset == len(exported)
    return checked, offset // 3


def compare_glb(path, targets):
    """Compare all unchanged primitives, old images and animation channels byte for byte."""
    old, before = load_glb(MODELS / path.name.replace("_16", "_15"))
    new, after = load_glb(path)
    for key in ("scene", "scenes", "animations", "extensionsUsed"):
        assert old[key] == new[key]
    for key in ("images", "textures"):
        assert old[key] == new[key][:len(old[key])]
    for a, b in zip(old["nodes"], new["nodes"], strict=True):
        if a["name"] == "CSAW":
            a["extras"]["purpose"] = b["extras"]["purpose"]
        assert a == b
    changed, pieces, replaced, preserved = set(), set(), set(), set()
    unchanged = triangles = previous_zero = 0
    for a, b in zip(old["meshes"], new["meshes"], strict=True):
        name = a["name"]
        assert b["name"] == name
        for p, q in zip(a["primitives"], b["primitives"], strict=True):
            mat = old["materials"][p["material"]]
            finish = new["materials"][q["material"]]
            if name in MODULES and mat["name"] in OLD:
                assert finish["name"] == NEW[OLD.index(mat["name"])]
                changed.add((name, finish["name"]))
                replaced.update((p["indices"], *p["attributes"].values()))
                previous_zero += zero_area(read_batch(old, before, p, ("POSITION",)))
                batch, count = check_corners(new, after, b, q, targets)
                assert pieces.isdisjoint(batch)
                pieces.update(batch)
                triangles += count
            else:
                assert p == q and mat == finish
                preserved.update((p["indices"], *p["attributes"].values()))
                unchanged += 1
    assert len(changed) == 6 and pieces == {o.name for o in targets}
    assert len(replaced) == 18 and replaced.isdisjoint(preserved)
    for i, acc in enumerate(old["accessors"]):
        if i not in replaced:
            assert acc == new["accessors"][i]
            view = acc["bufferView"]
            assert before[view] == after[view]
    return {"unchanged_meshes": len(old["meshes"]) - len(MODULES), "unchanged_primitives": unchanged,
            "replaced_primitives": len(changed), "checked_pieces": len(pieces),
            "checked_triangles": triangles, "v15_zero_area": previous_zero, "v16_zero_area": 0,
            "nonmanifold_edges": 0, "self_intersections": 0}


def reimport(path, count, baseline, expected_images=12):
    bpy.ops.wm.read_factory_settings(use_empty=True)
    bpy.ops.import_scene.gltf(filepath=str(path), import_pack_images=True)
    start = min(a.frame_range[0] for a in bpy.data.actions)
    end = max(a.frame_range[1] for a in bpy.data.actions)
    assert end - start == 551
    error = float(np.max(np.abs(poses(int(start)) - baseline)))
    assert error < 1e-5
    meshes = [o.data for o in bpy.context.scene.objects if o.type == "MESH"]
    assert len(meshes) == 22 and sum(len(m.polygons) for m in meshes) == count
    assert len(bpy.data.images) == expected_images and all(i.packed_file for i in bpy.data.images)
    return {"triangles": count, "first_frame": int(start), "last_frame": int(end), "max_matrix_error": error}


def main():
    if not bpy.app.background:
        raise RuntimeError("Use background Blender to avoid replacing the open document.")
    renders = ROOT / "renders"
    renders.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="review16-", dir=renders))
    proof = "--render" in sys.argv
    baseline, cuts, original, slots = snapshot(BASE)
    old_mask, bounds = silhouette()
    if proof:
        studio_proofs(out, "15")
    current, new_cuts, other, new_slots = snapshot(MODELS / "CSAW_16.blend")
    assert original == other and cuts == new_cuts
    assert np.array_equal(current, baseline)
    new_mask, new_bounds = silhouette()
    delta = int(np.count_nonzero(old_mask != new_mask))
    assert np.array_equal(bounds, new_bounds) and delta < 0.0001 * old_mask.sum()
    targets = objects()
    changed = {name for name in slots if slots[name] != new_slots[name]}
    assert len(changed) == 48 and changed == {ob.name for ob in targets}
    for ob in targets:
        assert ob.data.uv_layers.active.name == UV
        assert new_slots[ob.name] == (NEW[OLD.index(slots[ob.name][0])],)
    result = {
        "blender": bpy.app.version_string, "objects": len(original),
        "unchanged_base_meshes": sum(v[0] == "MESH" for v in original.values()),
        "changed_material_slots": sorted(changed), "packed_png": check_images(12),
        "modules": len(current[0]), "cuts": len(cuts), "frames": len(current),
        "max_matrix_error": float(np.max(np.abs(current - baseline))),
        "shroud_profile": {"samples": old_mask.size, "v15_hits": int(old_mask.sum()),
                           "v16_hits": int(new_mask.sum()), "changed_samples": delta},
        "reimport": {},
    }
    if proof:
        studio_proofs(out, "16")
    variants = [("", 894239), ("_Lite", 435985)]
    for suffix, count in variants:
        path = MODELS / f"CSAW_16{suffix}.glb"
        assert verify_model(path) == count
        if suffix:
            lite_segments(targets)
        result["reimport"][path.name] = compare_glb(path, targets)
    for suffix, count in variants:
        path = MODELS / f"CSAW_16{suffix}.glb"
        result["reimport"][path.name].update(reimport(path, count, baseline))
        if proof:
            render(out, "16-lite" if suffix else "16-full", imported=True, shots=DETAILS, base=BASE)
    report = json.dumps(result, ensure_ascii=False, indent=2)
    (out / "checks16.json").write_text(report + "\n", encoding="utf-8", newline="\n")
    print(report, "\nVerified", out)


if __name__ == "__main__":
    main()
