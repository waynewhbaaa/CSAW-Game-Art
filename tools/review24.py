"""Compare the V24 artwork with V23, reimport both glTF variants and optionally render the review set."""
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
from contour22 import separate
from finish24 import (BOTTOM, DARK, END, LID, PORT, ROLL, SIDE, SIZE, UPPER, UV,
                      charts, export_uv, panel, rolled)
from review14 import check_images, render, snapshot
from review16 import check_piece, read_batch, reimport
from review17 import check_compact, profile_offsets
from review19 import fonts, wire_shape
from review21 import tree
from window24 import (BASE, LOOKS, MARGINS, MODELS, MODULES, SHARED, TONES, bounds_for_frame,
                      gather, lite_segments, mapped_parts, objects, retained_faces, routes)

OPEN = [
    ("port", (0.211, 0.145, 0.048), (0.163, 1, 0.098), 0.923, 1848, 1056),
    ("inner", (0.21, 0.237, -0.158), (0.25, 1, 0.199), 0.937, 1848, 1056),
]
CLOSED = [
    ("lid", (0.21, 0.19, 0.035), (-0.27, 1, 0.19), 0.974, 1848, 1056),
    ("roll", (0.205, 0.19, -0.037), (-0.49, 1, -0.27), 0.326, 1600, 1200),
]
BACK = [
    ("port-back", (0.426, 0.145, 0.041), (0.26, 1, -0.137), 0.288, 1848, 1056),
    ("inner-back", (0.21, 0.261, -0.155), (-0.264, 1, 0.209), 0.303, 1848, 1056),
    ("lid-back", (-0.042, 0.19, 0.079), (0.655, 1, 0.282), 0.384, 1848, 1056),
    ("roll-back", (-0.168, 0.19, -0.051), (-0.67, 1, 0.14), 0.174, 1600, 1200),
]
POSE = [
    (185, ("port-pose", (0.218, 0.156, -0.044), (-0.246, 1, 0.141), 1.017, 1848, 1056)),
    (500, ("inner-pose", (0.208, 0.19, -0.012), (0.384, 1, 0.572), 1.043, 1848, 1056)),
    (176, ("lid-pose", (0.213, 0.21, 0.031), (-0.72, 1, 0.442), 0.98, 1848, 1056)),
    (504, ("roll-pose", (0.211, 0.207, -0.035), (0.72, 1, -0.236), 0.588, 1600, 1200)),
]
OVERVIEW = ("overview", (-0.15, 0, -0.502), (-0.26, 1, 0.163), 9.05, 2304, 1024)


def proofs(out, version, imported=False):
    scene = bpy.context.scene
    start = scene.frame_current
    scene.frame_set(start + 199)
    render(out, version, imported=imported, shots=OPEN if imported else OPEN + BACK[:2], base=BASE)
    if version == "24":
        render(out, version, shots=[OVERVIEW])
    scene.frame_set(start)
    render(out, version, shots=CLOSED if imported else CLOSED + BACK[2:])
    if imported:
        return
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
    for frame, shots in [(1, CLOSED), (200, OPEN)]:
        scene.frame_set(frame)
        render(out, version, shots=[(name + "-side", *view) for name, *view in shots])
    scene.frame_set(1)


def check_charts(targets):
    dg = bpy.context.evaluated_depsgraph_get()
    for key, ob in mapped_parts(targets).items():
        mesh = ob.evaluated_get(dg).data
        points = np.array([ob.matrix_world @ v.co for v in mesh.vertices])[[l.vertex_index for l in mesh.loops]]
        source = np.array([t.uv for t in mesh.uv_layers[UV].data])
        source[:, 1] = 1 - source[:, 1]
        ids = np.linalg.norm(charts(ob, points) - source[:, None, :], axis=2).argmin(axis=1)
        if rolled(key):
            ids = ids // 3
        triangles = np.array([t.loops for t in mesh.loop_triangles])
        assert not np.any(np.ptp(ids[triangles], axis=1)), key
        tiles = (ROLL, END) if rolled(key) else (panel(key)[0], BOTTOM, SIDE, DARK)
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
            for module in MODULES for ob in bpy.data.objects[module].children if ob.type == "MESH"
            for layer in ob.data.uv_layers if layer.name != UV}


def check_materials(targets, slots, new_slots):
    changed = {name for name in slots if slots[name] != new_slots[name]}
    assert changed == {ob.name for ob in mapped_parts(targets).values()}
    for (ob, index), role in routes(targets).items():
        assert new_slots[ob.name][index] == LOOKS[role][0]
        shader, = (n for n in ob.data.materials[index].node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        assert all(shader.inputs[k].is_linked for k in ("Base Color", "Metallic", "Roughness", "Normal"))
        assert ob.data.uv_layers.active.name == UV and ob.data.uv_layers[UV].active_render
    for key in ("13D01", "05R07"):
        for mat in targets[key].data.materials:
            if mat.name[:2] not in TONES:
                continue
            rgb, rough, metal, strength = TONES[mat.name[:2]]
            nodes = {n.type: n for n in mat.node_tree.nodes}
            shader = nodes["BSDF_PRINCIPLED"]
            assert abs(shader.inputs["Metallic"].default_value - metal) < 1e-6
            if strength is None:
                color = shader.inputs["Base Color"]
                value = shader.inputs["Roughness"]
            else:
                color = nodes["MIX_RGB"].inputs[1]
                value = nodes["MATH"].inputs[1]
                assert abs(nodes["NORMAL_MAP"].inputs["Strength"].default_value - strength) < 1e-6
            assert np.allclose(color.default_value, [*rgb, 1]) and abs(value.default_value - rough) < 1e-6
    return changed


def opposed(values):
    a, b, c = values[:, :3].reshape(-1, 3, 3).transpose(1, 0, 2)
    normals = values[:, 3:6].reshape(-1, 3, 3).mean(axis=1)
    return int(np.count_nonzero(np.sum(np.cross(b - a, c - a) * normals, axis=1) <= 0))


def local(xyz):
    return xyz[:, [0, 2, 1]] * (1, -1, 1)


def intersections(source, target):
    """Intersect each of the three edges with the other triangle for an occlusion sample."""
    p, q, r = target.transpose(1, 0, 2)
    normal = np.cross(q - p, r - p)
    area = (normal * normal).sum(axis=1)
    dist = ((source - p[:, None, :]) * normal[:, None, :]).sum(axis=2)
    end = np.roll(dist, -1, axis=1)
    a, b = np.nonzero((dist * end <= 0) & (dist != end))
    u = dist[a, b] / (dist[a, b] - end[a, b])
    pts = source[a, b] + (source[a, (b + 1) % 3] - source[a, b]) * u[:, None]
    edges = np.roll(target, -1, axis=1) - target
    side = np.cross(edges[a], pts[:, None, :] - target[a])
    inside = ((side * normal[a, None, :]).sum(axis=2) >= -1e-6 * area[a, None]).all(axis=1)
    return pts[inside]


def contact_frames(data, blocks, poses, window, subframes=False):
    """Compare the moving GLB meshes in node space. Exclude the nested hinge from lid/receiver tests."""
    matrices = poses.reshape(len(poses), 22, 4, 4)
    meshes = {m["name"]: m for m in data["meshes"] if m["name"] in MODULES}

    def points(group):
        keep = []
        for p in meshes[group]["primitives"]:
            name = data["materials"][p["material"]]["name"]
            if group == UPPER and (name.startswith("24 • Hinge /") or (group, name[:2]) in LOOKS):
                continue
            keep.append(read_batch(data, blocks, p, ("POSITION",)))
        return local(np.vstack(keep))

    lid, port, receiver = points(LID), points(PORT), points(UPPER)
    frame = local(np.vstack(window))
    # Reject distant triangles before building each moving BVH. Keep the full shell for ray tests.
    tests = [
        ("cover_to_port", 13, 20, lid, port),
        ("cover_to_receiver_excluding_hinge", 13, 2, lid, receiver),
        ("port_to_window", 20, 2, port, frame),
    ]
    if not subframes:
        tests.append(("port_to_receiver", 20, 2, port, receiver))
    result = {}
    hits = []
    for name, moving, fixed, xyz, obstacle in tests:
        relative = np.linalg.inv(matrices[:, fixed - 1]) @ matrices[:, moving - 1]
        unique, counts = np.unique(relative, axis=0, return_counts=True)
        fixed_tri = obstacle.reshape(-1, 3, 3)
        fixed_lo = fixed_tri.min(axis=1)
        fixed_hi = fixed_tri.max(axis=1)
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
            if name == "port_to_receiver" and not result["port_to_window"]:
                i, j = np.array(pairs).T
                a, b = source[i], target[j]
                hits.extend((intersections(a, b), intersections(b, a)))
        result[name] = total
    if not subframes and not result["port_to_window"]:
        shell = tree(receiver)
        # The sliding backdrop passes behind the upper shell. Probe the hidden boundary from outside.
        samples = np.unique(np.vstack(hits).round(6), axis=0)
        directions = [(0, 1, 0), (-0.7, 1, 0.25), (0.7, 1, 0.25), (0.1, 1, -0.5), (0, 1, 0.65),
                      (-1.2, 1, 0), (1.2, 1, 0), (-0.1, 1, 0), (-0.3, 1, 0), (-0.02, 1, 0), (-0.05, 1, 0.2)]
        exposed = 0
        for direction in directions:
            starts = samples + np.array(direction) * 1e-5
            exposed += sum(shell.ray_cast(p, direction)[0] is None for p in starts)
        result.update(boundary_samples=len(samples), sightlines_per_sample=len(directions), exposed_rays=exposed)
    return result


def check_band(band, lite, reference):
    """Compare every visible corner and the full seam around the remeshed planar back."""
    tris = np.vstack(band).reshape(-1, 3, 12)
    flat = np.all(tris[:, :, 2] == tris[:, :, 2].max(), axis=1)
    assert flat.sum() == (1426 if lite else 9724) and (~flat).sum() == 10432
    rear = tris[flat, :, :3].astype(float)
    a, b, c = rear.transpose(1, 0, 2)
    areas = np.cross(b - a, c - a)[:, 2] * 0.5
    assert np.all(areas > 0)
    points = rear.reshape(-1, 3)
    xy = points[:, :2]
    seam = np.any((xy == xy.min(axis=0)) | (xy == xy.max(axis=0)), axis=1)
    perimeter = np.unique(points[seam], axis=0)
    assert len(perimeter) == 354
    visible = tris[~flat].tobytes()
    if not lite:
        reference.update(visible=visible, perimeter=perimeter, area=areas.sum())
    else:
        assert visible == reference["visible"] and np.array_equal(perimeter, reference["perimeter"])
        assert abs(areas.sum() - reference["area"]) < 1e-9
    return {"visible_and_side_triangles": len(tris) - len(rear), "back_triangles": len(rear),
            "perimeter_points": len(perimeter)}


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
            for j in (1, 12, 19):
                poses[3 * frame + index, j] = modules[j].matrix_world
    scene.frame_set(0)
    data, blocks = load_glb(path)
    upper, = (m for m in data["meshes"] if m["name"] == UPPER)
    window = [read_batch(data, blocks, p, ("POSITION",)) for p in upper["primitives"]
              if data["materials"][p["material"]]["name"].startswith("24 • Window /")]
    assert len(window) == 2
    hits = contact_frames(data, blocks, poses, window, subframes=True)
    assert not any(hits.values())
    return {"samples": len(poses), **hits}


def compare_glb(path, targets, poses, bounds, reference):
    """Compare all retained geometry, scene data, old artwork and animation channels byte for byte."""
    old, before = load_glb(MODELS / path.name.replace("_24", "_23"))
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
    pivots = {n["name"]: n["translation"] for n in new["nodes"] if n["name"] in MODULES}
    lite = "_Lite" in path.name
    batches = gather(targets, pivots, dg, lite)
    parts = {key: [] for key in targets}
    band = []
    before_window = []
    after_window = []
    preserved, replaced, adjusted = set(), set(), set()
    unchanged = old_count = old_opposed = retained = 0
    keys = ("POSITION", "NORMAL")
    by_name = {v[0]: role for role, v in LOOKS.items()}

    def verify_surface(p, group):
        role = by_name[new["materials"][p["material"]]["name"]]
        assert role[0] == group
        values = read_batch(new, after, p, (*keys, "TEXCOORD_0", "TANGENT"))
        assert not opposed(values.astype(float)), role
        start = 0
        for key, expected in batches.pop(role):
            actual = values[start:start + len(expected)]
            assert np.array_equal(actual[:, :8], expected), key
            if key == "08C01":
                band.append(actual)
            parts[key].append(actual[:, :3])
            if key.startswith("06D"):
                after_window.append(actual[:, :3])
            start += len(expected)
        assert start == len(values)

    for a, b in zip(old["meshes"], new["meshes"], strict=True):
        group = a["name"]
        extra = 2 if group == UPPER else 0
        assert {**a, "primitives": b["primitives"]} == b
        assert len(b["primitives"]) == len(a["primitives"]) + extra
        for p, q in zip(a["primitives"], b["primitives"][:len(a["primitives"])], strict=True):
            mat = old["materials"][p["material"]]
            finish = new["materials"][q["material"]]
            code = mat["name"][:2]
            role = group, code
            streams = {p["indices"], *p["attributes"].values()}
            for target in p.get("targets", []):
                streams.update(target.values())
            if (group == UPPER and code in SHARED) or (group == LID and code in MARGINS):
                assert p == q and mat == finish and "targets" not in p
                replaced.update(streams)
                attrs = tuple(p["attributes"])
                values = read_batch(old, before, p, attrs)
                prev = read_batch(old, before, p, keys)
                if group == UPPER:
                    key, count = SHARED[code]
                    name = targets[key].name
                    mask = separate(prev[:, :3], pivots[group], bounds, (name,))[name]
                    assert mask.sum() == count
                    before_window.append(prev[np.repeat(mask, 3), :3])
                    keep = ~mask
                else:
                    keep = retained_faces(targets["13D01"], mat["name"], pivots[group], prev[:, :3], dg)
                    parts["13D01"].append(prev[np.repeat(keep, 3), :3])
                current = read_batch(new, after, q, attrs)
                assert current.tobytes() == values[np.repeat(keep, 3)].tobytes()
                retained += len(current) // 3
                old_count += int((~keep).sum())
                old_opposed += opposed(prev[np.repeat(~keep, 3)].astype(float))
            elif role in LOOKS:
                assert "targets" not in p
                assert {**p, "attributes": q["attributes"], "material": q["material"]} == q
                assert all(q["attributes"][k] == v for k, v in p["attributes"].items())
                assert finish["name"] == LOOKS[role][0]
                replaced.update(streams)
                prev = read_batch(old, before, p, keys)
                old_count += len(prev) // 3
                old_opposed += opposed(prev.astype(float))
                verify_surface(q, group)
            else:
                assert p == q
                preserved.update(streams)
                if (group == LID and code in TONES) or (group == PORT and code == "54"):
                    rgb, rough, metal, strength = TONES[code]
                    pbr = {**mat["pbrMetallicRoughness"], "baseColorFactor": [*rgb, 1],
                           "roughnessFactor": rough, "metallicFactor": metal}
                    expected = {**mat, "pbrMetallicRoughness": pbr}
                    if strength is not None:
                        expected["normalTexture"] = {**mat["normalTexture"], "scale": strength}
                    assert expected == finish
                    adjusted.add(code)
                else:
                    assert mat == finish
                    unchanged += 1
                if group == PORT or group == LID:
                    key = "05R07" if group == PORT else "13D01"
                    parts[key].append(read_batch(new, after, q, ("POSITION",)))
        for q in b["primitives"][len(a["primitives"]):]:
            verify_surface(q, group)
    assert not batches and adjusted == TONES.keys()
    assert replaced.isdisjoint(preserved) and unchanged == 169 and retained == 14986
    for i, acc in enumerate(old["accessors"]):
        if i not in replaced:
            assert acc == new["accessors"][i]
            view = acc["bufferView"]
            assert before[view] == after[view]
    for key, values in parts.items():
        check_piece(key, np.vstack(values))
    lid = sum(map(len, parts["13D01"])) // 3
    text = sum(map(len, parts["05R07"])) // 3
    assert (lid, text) == (11996, 1372)
    checked = sum(sum(map(len, values)) for values in parts.values()) // 3
    assert old_count == 52792 and checked == (39162 if lite else 62728)
    assert old_opposed == 1
    previous = contact_frames(old, before, poses, before_window)
    current = contact_frames(new, after, poses, after_window)
    assert previous == {"cover_to_port": 218, "cover_to_receiver_excluding_hinge": 221,
                        "port_to_window": 552, "port_to_receiver": 552}
    assert not current["cover_to_port"] and not current["cover_to_receiver_excluding_hinge"]
    assert not current["port_to_window"] and not current["exposed_rays"]
    assert current["port_to_receiver"] == 148
    return {"unchanged_meshes": len(old["meshes"]) - 3, "unchanged_primitives": unchanged,
            "retained_triangles_in_split_primitives": retained, "retextured_primitives": len(LOOKS),
            "retuned_materials": len(adjusted), "unchanged_outer_cover_triangles": lid,
            "unchanged_letter_triangles": text, "checked_pieces": len(parts),
            "v23_triangles": old_count + lid + text, "checked_triangles": checked,
            "zero_area": 0, "v23_opposed_mean_normals": old_opposed, "opposed_mean_normals": 0,
            "nonmanifold_edges": 0, "self_intersections": 0, "cross_chart_triangles": 0,
            "band": check_band(band, lite, reference),
            "v23_contact_frames": previous, "contact_frames": current}


def main():
    if not bpy.app.background:
        raise RuntimeError("Use background Blender to avoid replacing the open document.")
    renders = ROOT / "renders"
    renders.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="review24-", dir=renders))
    proof = "--render" in sys.argv
    baseline, cuts, original, slots = snapshot(BASE)
    bounds = bounds_for_frame(objects())
    uvs = old_uvs()
    wire = wire_shape()
    text = fonts()
    offsets = profile_offsets()
    if proof:
        proofs(out, "23")
    current, new_cuts, other, new_slots = snapshot(MODELS / "CSAW_24.blend")
    assert original.keys() == other.keys() and cuts == new_cuts and text == fonts()
    assert wire == wire_shape() and uvs == old_uvs()
    moved = {name for name, data in original.items() if data[2] != other[name][2]}
    targets = objects()
    expected = {"06D02", "06D03"} | {f"08E{i:02d}" for i in range(3, 11)}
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
        "changed_material_slots": sorted(changed), "packed_png": check_images(36),
        "modules": len(current[0]), "cuts": len(cuts), "frames": len(current),
        "max_matrix_error": float(np.max(np.abs(current - baseline))), "reimport": {},
    }
    if proof:
        proofs(out, "24")
    reference = {}
    variants = [("", 778430), ("_Lite", 387577)]
    for suffix, count in variants:
        path = MODELS / f"CSAW_24{suffix}.glb"
        assert verify_model(path) == count
        if suffix:
            lite_segments(targets)
        check_charts(targets)
        report = compare_glb(path, targets, baseline, bounds, reference)
        result["reimport"][path.name] = report
    for suffix, count in variants:
        path = MODELS / f"CSAW_24{suffix}.glb"
        report = result["reimport"][path.name]
        report.update(reimport(path, count, baseline, expected_images=36))
        report["compact"] = check_compact(offsets)
        if proof:
            proofs(out, "24-lite" if suffix else "24-full", imported=True)
        report["subframes"] = check_subframes(path)
    report = json.dumps(result, ensure_ascii=False, indent=2)
    (out / "checks24.json").write_text(report + "\n", encoding="utf-8", newline="\n")
    print(report, "\nVerified", out)


if __name__ == "__main__":
    main()
