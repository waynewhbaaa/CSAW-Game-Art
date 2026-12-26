"""Compare the V23 artwork with V22, reimport both glTF variants and optionally render the review set."""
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
from finish23 import BOLT, GROUP, LEGEND, PAINT, SIDES, SIZE, UV, charts, kind, tile_for
from review14 import check_images, render, snapshot
from review16 import check_piece, read_batch, reimport
from review17 import check_compact, profile_offsets
from review19 import fonts, wire_shape
from review21 import tree
from stamp23 import BASE, BORDERS, LOOKS, MODELS, corners, lite_segments, objects

CLOSE = [
    ("seal", (-0.092, -0.186, -0.398), (0.306, -1, 0.187), 0.489, 1600, 1200),
    ("legend", (0.601, -0.151, -0.397), (-0.17, -1, 0.125), 0.372, 1848, 1056),
    ("bank", (0.606, 0.151, -0.409), (-0.238, 1, 0.18), 0.362, 1848, 1056),
    ("stud", (1.119, -0.156, -0.289), (-0.376, -1, 0.325), 0.263, 1600, 1200),
]
BACK = [
    ("seal-back", (-0.096, -0.186, -0.419), (-0.34, -1, -0.385), 0.432, 1600, 1200),
    ("legend-back", (0.67, -0.151, -0.392), (0.474, -1, -0.2), 0.452, 1848, 1056),
    ("bank-back", (0.144, 0.181, -0.291), (0.27, 1, -0.144), 0.192, 1848, 1056),
    ("stud-back", (-0.349, 0.153, -0.277), (-0.38, 1, 0.015), 0.249, 1600, 1200),
]
POSE = [
    (396, ("seal-pose", (-0.066, -0.176, -0.544), (0.284, -1, -0.149), 1.07, 1600, 1200)),
    (443, ("legend-pose", (0.604, -0.165, -0.377), (0.29, -1, 0.217), 0.95, 1848, 1056)),
    (235, ("bank-pose", (0.749, 0.151, -0.409), (-0.258, 1, -0.144), 0.914, 1848, 1056)),
    (315, ("stud-pose", (1.046, 0.15, -0.352), (0.19, 1, 0.19), 0.657, 1600, 1200)),
]
OVERVIEW = ("overview", (0, 0, -0.415), (0.33, 1, 0.24), 8.82, 2304, 1024)


def proofs(out, version):
    scene = bpy.context.scene
    render(out, version, shots=CLOSE + BACK)
    if version == "23":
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
    for ob, key in targets.items():
        ev = ob.evaluated_get(dg)
        mesh = ev.data
        pos = np.array([ev.matrix_world @ v.co for v in mesh.vertices])
        candidates = charts(ob, pos[[loop.vertex_index for loop in mesh.loops]])
        uv = np.array([item.uv for item in mesh.uv_layers[UV].data], float)
        uv[:, 1] = 1 - uv[:, 1]
        chart = np.linalg.norm(candidates - uv[:, None, :], axis=2).argmin(axis=1)
        regions = (tile_for(ob), *(SIDES[2:] if key in PAINT else SIDES[:2]))
        tri = np.array([tuple(t.loops) for t in mesh.loop_triangles])
        assert not np.any(np.ptp(chart[tri], axis=1)), ob.name
        a, b, c = uv[tri].transpose(1, 0, 2)
        assert np.all((b[:, 0] - a[:, 0]) * (c[:, 1] - a[:, 1]) !=
                      (b[:, 1] - a[:, 1]) * (c[:, 0] - a[:, 0])), ob.name
        for index in set(chart):
            x, y, w, h = regions[index]
            xy = uv[chart == index] * SIZE
            assert np.all(xy.min(axis=0) >= (x + 6, y + 6)), (ob.name, index, xy.min(axis=0))
            assert np.all(xy.max(axis=0) <= (x + w - 6, y + h - 6)), (ob.name, index, xy.max(axis=0))


def receiver_uvs():
    """Preserve all existing UV layers, including the V22 controls."""
    return {(ob.name, layer.name): tuple(tuple(v.uv) for v in layer.data)
            for ob in bpy.data.objects[GROUP].children if ob.type == "MESH"
            for layer in ob.data.uv_layers if layer.name != UV}


def check_materials(targets, slots, new_slots):
    changed = {name for name in slots if slots[name] != new_slots[name]}
    assert changed == {ob.name for ob in targets}
    for ob, key in targets.items():
        border = tuple(v[0] for v in BORDERS.values()) if key in LEGEND else ()
        assert new_slots[ob.name] == border + (LOOKS[key][0],)
        mat = ob.data.materials[len(border)]
        shader, = (n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED")
        assert all(shader.inputs[k].is_linked for k in ("Base Color", "Metallic", "Roughness", "Normal"))
        assert ob.data.uv_layers.active.name == UV and ob.data.uv_layers[UV].active_render
    return changed


def original_bounds():
    """Separate the V22 caps, seats and painted marks by their evaluated extents."""
    dg = bpy.context.evaluated_depsgraph_get()
    result = {}
    for ob, key in objects().items():
        if key in LEGEND:
            continue
        ev = ob.evaluated_get(dg)
        xyz = np.array([ev.matrix_world @ v.co for v in ev.data.vertices])
        result.setdefault(ob.data.materials[0].name, {})[ob.name] = xyz.min(axis=0), xyz.max(axis=0)
    return result


def opposed(values):
    a, b, c = values[:, :3].reshape(-1, 3, 3).transpose(1, 0, 2)
    normals = values[:, 3:6].reshape(-1, 3, 3).mean(axis=1)
    return int(np.count_nonzero(np.sum(np.cross(b - a, c - a) * normals, axis=1) <= 0))


def verify_corners(values, key, targets, pivot, parts):
    dg = bpy.context.evaluated_depsgraph_get()
    start = 0
    for ob, material in targets.items():
        if key != material:
            continue
        expected = corners(ob, pivot, dg)
        actual = values[start:start + len(expected)]
        if key in LEGEND:
            # Preserve the original GLB positions even where the two exporters round differently.
            assert np.max(np.abs(expected[:, :3] - actual[:, :3])) < 2e-7
            assert np.array_equal(expected[:, 6:], actual[:, 6:])
        else:
            assert np.array_equal(expected, actual), ob.name
            check_piece(ob.name, actual[:, :3])
        parts[ob.name] = actual[:, :3]
        start += len(expected)
    assert start == len(values)


def local(xyz):
    return xyz[:, [0, 2, 1]] * (1, -1, 1)


def lettering(panels, faces):
    """Trace corners, edge midpoints and centre of every exported emblem and letter face."""
    a, b, c = faces.reshape(-1, 3, 3).transpose(1, 0, 2)
    samples = np.vstack((a, b, c, (a + b) / 2, (a + c) / 2, (b + c) / 2, (a + b + c) / 3))
    gaps = []
    for x, y, z in samples:
        hit = panels.ray_cast((x, -0.4, z), (0, 1, 0))[0]
        assert hit is not None
        gaps.append(hit.y - y)
    assert min(gaps) > 0.00013 and max(gaps) < 0.0002
    return {"samples": len(gaps), "min_relief": round(min(gaps), 7), "max_relief": round(max(gaps), 7)}


def placement(panels, parts, pivot):
    """Check both sides of the front panel and the twelve painted details on the rear web."""
    world = {name: local(points + pivot) for name, points in parts.items()}
    touching = sum(bool(panels.overlap(tree(v))) for name, v in world.items() if name.startswith("Mark •"))
    off_panel = obscured = samples = pairs = 0
    for name, points in world.items():
        if not name.startswith("Pin • head"):
            continue
        bed = world[name.replace("head", "bed")]
        center = (points.min(axis=0) + points.max(axis=0)) / 2
        seat = (bed.min(axis=0) + bed.max(axis=0)) / 2
        assert np.max(np.abs(center[[0, 2]] - seat[[0, 2]])) < 1e-6
        assert np.all(np.ptp(points[:, [0, 2]], axis=0) < np.ptp(bed[:, [0, 2]], axis=0))
        pairs += 1
        if center[0] > 0:
            continue
        for face in (points, bed):
            side = np.sign(center[1])
            radius = np.ptp(face[:, 0]) / 2
            front = np.max(np.abs(face[:, 1]))
            for angle in np.arange(128) * np.pi / 64:
                x = center[0] + 0.97 * radius * np.cos(angle)
                z = center[2] + 0.97 * radius * np.sin(angle)
                hit = panels.ray_cast((x, 0.35 * side, z), (0, -side, 0))[0]
                samples += 1
                off_panel += int(hit is None or side * hit.y < 0.14)
                obscured += int(hit is not None and side * hit.y > front)
    assert pairs == 8 and samples == 512
    return {"concentric_pairs": pairs, "marks_touching_panel": touching, "front_samples": samples,
            "outside_panel": off_panel, "behind_adjacent_bevel": obscured}


def contact_frames(data, blocks, poses, parts):
    """Test the exported details against neighbouring moving modules in their local frames."""
    matrices = poses.reshape(len(poses), 22, 4, 4)
    points = local(np.vstack(list(parts.values())))
    result = {}
    for target in ("12_Bolt catch", "22_Selector"):
        mesh, = (m for m in data["meshes"] if m["name"] == target)
        xyz = np.vstack([read_batch(data, blocks, p, ("POSITION",)) for p in mesh["primitives"]])
        neighbour = tree(local(xyz))
        relative = np.linalg.inv(matrices[:, int(target[:2]) - 1]) @ matrices[:, 2]
        unique, counts = np.unique(relative, axis=0, return_counts=True)
        total = 0
        for transform, frames in zip(unique, counts, strict=True):
            transformed = points @ transform[:3, :3].T + transform[:3, 3]
            if neighbour.overlap(tree(transformed)):
                total += int(frames)
        assert total == 0, (target, total)
        result[target] = total
    return result


def compare_glb(path, targets, poses, bounds):
    """Compare all retained geometry, scene data, old artwork and animation channels byte for byte."""
    old, before = load_glb(MODELS / path.name.replace("_23", "_22"))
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
    pivot = next(n["translation"] for n in new["nodes"] if n["name"] == GROUP)
    revised, previous = {}, {}
    glyphs, borders = [], []
    for a, b in zip(old["materials"], new["materials"][:len(old["materials"])], strict=True):
        if a["name"] not in LEGEND:
            assert a == b
    changed, replaced, preserved = set(), set(), set()
    unchanged = kept = old_opposed = 0
    details = LOOKS | BORDERS
    for a, b in zip(old["meshes"], new["meshes"], strict=True):
        assert {**a, "primitives": b["primitives"]} == b
        for p, q in zip(a["primitives"], b["primitives"], strict=True):
            mat = old["materials"][p["material"]]
            finish = new["materials"][q["material"]]
            key = mat["name"]
            streams = {p["indices"], *p["attributes"].values()}
            for target in p.get("targets", []):
                streams.update(target.values())
            if a["name"] != GROUP or (key not in details and key != BOLT):
                assert p == q and mat == finish
                preserved.update(streams)
                unchanged += 1
                continue
            assert key not in changed and "targets" not in p
            changed.add(key)
            assert {**p, "attributes": q["attributes"], "material": q["material"]} == q
            assert all(q["attributes"][k] == v for k, v in p["attributes"].items())
            prev = read_batch(old, before, p, ("POSITION", "NORMAL")).astype(float)
            if key in bounds:
                replaced.update(streams)
                selected = separate(prev[:, :3], pivot, bounds[key], tuple(bounds[key]))
                for name, mask in selected.items():
                    part = prev.reshape(-1, 3, 6)[mask].reshape(-1, 6)
                    previous[name] = part[:, :3]
                    old_opposed += opposed(part)
                retain = ~np.logical_or.reduce(list(selected.values()))
                if key == BOLT:
                    keys = tuple(p["attributes"])
                    current = read_batch(new, after, q, keys)
                    retained = read_batch(old, before, p, keys)[np.repeat(retain, 3)]
                    assert p == q and mat == finish and current.tobytes() == retained.tobytes()
                    kept = len(current) // 3
                    continue
                assert not retain.any()
            else:
                preserved.update(streams)
            assert finish["name"] == details[key][0]
            if key in BORDERS:
                _, rgb, metal, rough = BORDERS[key]
                assert finish["pbrMetallicRoughness"] == {
                    "baseColorFactor": [*rgb, 1], "metallicFactor": metal, "roughnessFactor": rough}
            keys = ("POSITION", "NORMAL") if key in BORDERS else ("POSITION", "NORMAL", "TEXCOORD_0")
            values = read_batch(new, after, q, keys).astype(float)
            assert not opposed(values), key
            if key in BORDERS:
                borders.append(values[:, :3])
            else:
                if key in LEGEND:
                    glyphs.append(values[:, :3])
                verify_corners(values, key, targets, pivot, revised)
    assert changed == details.keys() | {BOLT}
    assert replaced.isdisjoint(preserved) and unchanged == 191 and kept == 4096
    for i, acc in enumerate(old["accessors"]):
        if i not in replaced:
            assert acc == new["accessors"][i]
            view = acc["bufferView"]
            assert before[view] == after[view]
    assert len(previous) == 36 and len(revised) == len(targets) == 42
    # Check the original lettering as one closed mesh across its four material boundaries.
    letters = np.vstack(glyphs + borders)
    check_piece("Emblem and lettering", letters)
    mesh, = (m for m in new["meshes"] if m["name"] == GROUP)
    panel, = (p for p in mesh["primitives"]
              if new["materials"][p["material"]]["name"] == "16 • Black / satin graphite")
    panels = tree(local(read_batch(new, after, panel, ("POSITION",)) + pivot))
    relief = lettering(panels, local(np.vstack(glyphs) + pivot))
    old_placement = placement(panels, previous, pivot)
    current = placement(panels, revised, pivot)
    assert current["marks_touching_panel"] == 12
    assert not current["outside_panel"] and not current["behind_adjacent_bevel"]
    assert not old_placement["marks_touching_panel"] and old_placement["outside_panel"] > 0
    assert old_opposed == 158
    return {"unchanged_meshes": len(old["meshes"]) - 1, "unchanged_primitives": unchanged,
            "retained_triangles_in_split_primitive": kept, "retextured_primitives": len(LOOKS),
            "checked_pieces": len(revised), "unchanged_letter_triangles": len(letters) // 3,
            "v22_triangles": (sum(map(len, previous.values())) + len(letters)) // 3,
            "checked_triangles": (sum(map(len, revised.values())) + sum(map(len, borders))) // 3,
            "zero_area": 0, "v22_opposed_mean_normals": old_opposed, "opposed_mean_normals": 0,
            "nonmanifold_edges": 0, "self_intersections": 0, "cross_chart_triangles": 0,
            "lettering": relief, "v22_placement": old_placement, "placement": current,
            "contact_frames": contact_frames(new, after, poses, revised | {"edges": np.vstack(borders)})}


def main():
    if not bpy.app.background:
        raise RuntimeError("Use background Blender to avoid replacing the open document.")
    renders = ROOT / "renders"
    renders.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="review23-", dir=renders))
    proof = "--render" in sys.argv
    baseline, cuts, original, slots = snapshot(BASE)
    bounds = original_bounds()
    uvs = receiver_uvs()
    wire = wire_shape()
    text = fonts()
    offsets = profile_offsets()
    if proof:
        proofs(out, "22")
    current, new_cuts, other, new_slots = snapshot(MODELS / "CSAW_23.blend")
    assert original.keys() == other.keys() and cuts == new_cuts and text == fonts()
    assert wire == wire_shape() and uvs == receiver_uvs()
    moved = {name for name, data in original.items() if data[2] != other[name][2]}
    targets = objects()
    assert moved == {ob.name for ob, key in targets.items() if key in PAINT or kind(ob) in {"head", "bed"}}
    assert len(moved) == 28
    for name, data in original.items():
        assert data[:2] == other[name][:2] and data[3] == other[name][3], name
    assert np.array_equal(current, baseline) and np.array_equal(offsets, profile_offsets())
    changed = check_materials(targets, slots, new_slots)
    result = {
        "blender": bpy.app.version_string, "objects": len(original),
        "unchanged_base_meshes": sum(v[0] == "MESH" for v in original.values()),
        "unchanged_text": len(text), "unchanged_bezier_points": len(wire),
        "adjusted_local_transforms": sorted(moved),
        "changed_material_slots": sorted(changed), "packed_png": check_images(33),
        "modules": len(current[0]), "cuts": len(cuts), "frames": len(current),
        "max_matrix_error": float(np.max(np.abs(current - baseline))), "reimport": {},
    }
    if proof:
        proofs(out, "23")
    variants = [("", 781862), ("_Lite", 414575)]
    for suffix, count in variants:
        path = MODELS / f"CSAW_23{suffix}.glb"
        assert verify_model(path) == count
        if suffix:
            lite_segments(targets)
        check_charts(targets)
        report = compare_glb(path, targets, baseline, bounds)
        result["reimport"][path.name] = report
    for suffix, count in variants:
        path = MODELS / f"CSAW_23{suffix}.glb"
        report = result["reimport"][path.name]
        report.update(reimport(path, count, baseline, expected_images=33))
        report["compact"] = check_compact(offsets)
        if proof:
            render(out, "23-lite" if suffix else "23-full", imported=True, shots=CLOSE, base=BASE)
    report = json.dumps(result, ensure_ascii=False, indent=2)
    (out / "checks23.json").write_text(report + "\n", encoding="utf-8", newline="\n")
    print(report, "\nVerified", out)


if __name__ == "__main__":
    main()
