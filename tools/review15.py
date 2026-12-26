"""Check V15 in Blender and optionally render matched views of the two projects and both GLBs."""
import json
import sys
import tempfile
from pathlib import Path

import bmesh
import bpy
import numpy as np
from mathutils.bvhtree import BVHTree

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from artwork import load_glb
from check import verify_model
from peq15 import FINISH, GLASS, GLAZED, MODELS, MODULE, PARTS, SHELL
from review14 import check_images, poses, render, snapshot

BASE = MODELS / "CSAW_14.blend"
SHOTS = [
    ("shell", (-2.045, 0, 0.512), (-0.62, 1, 0.69), 1.66, 1680, 1018),
    ("top", (-2.045, -0.002, 0.533), (0, -0.03, 1), 1.44, 1584, 926),
    ("left", (-2.045, 0, 0.502), (0.52, -1, 0.46), 1.66, 1624, 952),
]
OVERVIEW = ("overview", (0, 0, -0.415), (0.33, 1, 0.24), 8.82, 2304, 1024)


def topology(mesh):
    """Test the isolated shell, excluding pairs of triangles sharing vertices."""
    bm = bmesh.new()
    try:
        bm.from_mesh(mesh)
        bmesh.ops.triangulate(bm, faces=list(bm.faces))
        bm.faces.index_update()
        bm.faces.ensure_lookup_table()
        assert bm.calc_volume(signed=True) > 0
        assert min(f.calc_area() for f in bm.faces) > 1e-9
        assert all(e.is_manifold and e.is_contiguous for e in bm.edges)
        tree = BVHTree.FromBMesh(bm)
        hits = sum(i < j and not set(bm.faces[i].verts).intersection(bm.faces[j].verts)
                   for i, j in tree.overlap(tree))
        assert hits == 0
        return {"triangles": len(bm.faces), "nonmanifold_edges": 0, "self_intersections": hits}
    finally:
        bm.free()


def compare_glb(path):
    old, before = load_glb(MODELS / path.name.replace("_15", "_14"))
    new, after = load_glb(path)
    assert old["animations"] == new["animations"]
    same = 0
    for a, b in zip(old["meshes"], new["meshes"], strict=True):
        if a["name"] == MODULE:
            continue
        assert a == b
        for p in a["primitives"]:
            assert old["materials"][p["material"]] == new["materials"][p["material"]]
            for i in [p["indices"], *p["attributes"].values()]:
                assert old["accessors"][i] == new["accessors"][i]
                view = old["accessors"][i]["bufferView"]
                assert before[view] == after[view]
        same += 1
    assert same == 21
    batch = next(m for m in new["meshes"] if m["name"] == MODULE)
    p, = [p for p in batch["primitives"] if new["materials"][p["material"]]["name"] == FINISH]

    def array(index, dtype):
        return np.frombuffer(after[new["accessors"][index]["bufferView"]], dtype).reshape(-1, 3)

    # The housing is the first connected component in the sand atlas. Re-weld
    # UV splits before checking the actual exported triangles for closed edges.
    pos = array(p["attributes"]["POSITION"], "<f4")
    faces = array(p["indices"], "<u2")
    points, ids = np.unique(pos[faces].reshape(-1, 3), axis=0, return_inverse=True)
    triangles = ids.reshape(-1, 3)
    selected = np.zeros(len(points), bool)
    selected[triangles[0]] = True
    while True:
        group = selected[triangles].any(axis=1)
        if selected[triangles[group]].all():
            break
        selected[triangles[group]] = True
    used, idx = np.unique(triangles[group], return_inverse=True)
    assert np.ptp(points[used], axis=0).max() > 0.8
    mesh = bpy.data.meshes.new("Export check")
    try:
        mesh.from_pydata(points[used].tolist(), [], idx.reshape(-1, 3).tolist())
        return {"unchanged_other_meshes": same, "housing": topology(mesh)}
    finally:
        bpy.data.meshes.remove(mesh)


def main():
    if not bpy.app.background:
        raise RuntimeError("Use background Blender to avoid replacing the open document.")
    renders = ROOT / "renders"
    renders.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="review15-", dir=renders))
    proof = "--render" in sys.argv
    baseline, cuts, objects, slots = snapshot(BASE)
    if proof:
        render(out, "14", shots=SHOTS)
    current, new_cuts, other, new_slots = snapshot(MODELS / "CSAW_15.blend")
    assert objects.keys() == other.keys() and cuts == new_cuts
    assert {name for name in objects if objects[name] != other[name]} == {SHELL}
    assert objects[SHELL][:3] == other[SHELL][:3]
    assert np.array_equal(current, baseline)
    painted = {part for parts in PARTS.values() for part in parts}
    changes = {name for name in slots if slots[name] != new_slots[name]}
    assert changes == painted | GLAZED
    for name in changes:
        ob = bpy.data.objects[name]
        assert ob.parent.name == MODULE
        if name in painted:
            assert ob.data.uv_layers.active.name == "15 • Sand" and new_slots[name] == (FINISH,)
        else:
            assert new_slots[name] == (GLASS,)
    result = {
        "blender": bpy.app.version_string, "objects": len(objects),
        "unchanged_mesh_geometry": sum(v[0] == "MESH" and k != SHELL for k, v in objects.items()),
        "housing": topology(bpy.data.objects[SHELL].data), "changed_material_slots": sorted(changes),
        "packed_png": check_images(9), "modules": len(current[0]), "cuts": len(cuts),
        "frames": len(current), "max_matrix_error": float(np.max(np.abs(current - baseline))), "reimport": {},
    }
    if proof:
        render(out, "15", shots=SHOTS + [OVERVIEW])
    for suffix, count in [("", 917444), ("_Lite", 454542)]:
        path = MODELS / f"CSAW_15{suffix}.glb"
        assert verify_model(path) == count
        check = compare_glb(path)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=str(path), import_pack_images=True)
        start = min(a.frame_range[0] for a in bpy.data.actions)
        end = max(a.frame_range[1] for a in bpy.data.actions)
        assert end - start == 551
        error = float(np.max(np.abs(poses(int(start)) - baseline)))
        assert error < 1e-5
        meshes = [o.data for o in bpy.context.scene.objects if o.type == "MESH"]
        assert len(meshes) == 22 and sum(len(m.polygons) for m in meshes) == count
        assert len(bpy.data.images) == 9 and all(i.packed_file for i in bpy.data.images)
        result["reimport"][path.name] = {**check, "triangles": count, "first_frame": int(start),
                                        "last_frame": int(end), "max_matrix_error": error}
        if proof:
            render(out, "15-lite" if suffix else "15-full", imported=True, shots=SHOTS[:1], base=BASE)
    report = json.dumps(result, ensure_ascii=False, indent=2)
    (out / "checks15.json").write_text(report + "\n", encoding="utf-8", newline="\n")
    print(report, "\nVerified", out)


if __name__ == "__main__":
    main()
