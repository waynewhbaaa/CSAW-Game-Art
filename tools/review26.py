"""Verify the V26 ensemble pass, then optionally render the matched views."""
import hashlib
import json
import sys
import tempfile
from pathlib import Path

import bpy
import numpy as np
from mathutils import Vector

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "tools"))
from artwork import load_glb
from assist25 import LOOKS as ASSIST
from bevel26 import PRINT, TEXT, legacy_parts, process, retain_edges, sample, simplify
from check import verify_model
from contact26 import ATTRIBUTE, CLEAR, collect, field, project
from ensemble26 import (BASE, EXTRA, FRAMES, LOOKS, MODELS, corners, extra_parts, groups, label,
                        prepare, reduce)
from finish26 import MAPS, SIZE, UV, charts, export_uv
from palette26 import REPAINT, TRIM, trim_factors
from review14 import snapshot
from review16 import check_piece, read_batch, reimport, zero_area
from review17 import check_compact, profile_offsets
from review19 import fonts
from review21 import tree
from review24 import (check_subframes as cover_subframes, contact_frames as cover_frames,
                      local, opposed)
from review25 import check_subframes, contact_frames
from views26 import proofs


def original_layers():
    """Record all existing UV coordinates and editable control points, including the lead."""
    uv, curves = {}, {}
    for ob in bpy.context.scene.objects:
        if ob.type == "MESH":
            for layer in ob.data.uv_layers:
                if layer.name != UV:
                    values = field(layer.data, "uv", 2)
                    uv[ob.name, layer.name] = hashlib.sha256(values.tobytes()).digest()
        elif ob.type == "CURVE":
            curves[ob.name] = [[(tuple(p.co), tuple(p.handle_left), tuple(p.handle_right), p.radius, p.tilt)
                                for p in s.bezier_points] for s in ob.data.splines]
    return uv, curves


def packed_images():
    names = set()
    for image in bpy.data.images:
        if image.type != "IMAGE":
            continue
        raw = image.filepath.replace("\\", "/")
        assert raw.startswith("//surface/") and image.packed_file
        path = Path(raw[2:])
        parent = "surface/26" if path.stem in REPAINT else "surface"
        assert path.parent.as_posix() == parent
        assert image.packed_files[0].filepath.replace("\\", "/") == raw
        assert image.packed_file.data == (MODELS / path).read_bytes(), path
        names.add(path.stem)
    assert len(names) == 42 and names >= REPAINT | set(MAPS)
    return sorted(names)


def check_scene(parts, slots, new_slots):
    targets = {ob.name: label(key) for key, obs in parts.items() for ob in obs}
    letters = [ob for ob in groups()[5].children if ob.type == "FONT"]
    assert len(letters) == 2
    for ob in letters:
        mod, = ob.modifiers
        assert mod.type == "SHRINKWRAP" and mod.target.name.startswith("Grip • upper island")
        targets[ob.name] = PRINT
    assert {n for n in slots if slots[n] != new_slots[n]} == targets.keys()
    assert all(new_slots[name] == (mat,) for name, mat in targets.items())
    dg = bpy.context.evaluated_depsgraph_get()
    colored = vertices = meshes = 0
    for ob in list(bpy.context.scene.objects):
        if ob.type != "MESH":
            continue
        meshes += 1
        mesh = ob.evaluated_get(dg).data
        points = field(mesh.vertices, "co", 3)
        faces = field(mesh.loop_triangles, "vertices", 3, np.int32)
        check_piece(ob.name, points[faces.ravel()])
        mask = ob.data.color_attributes.get(ATTRIBUTE)
        if any(mat.name in CLEAR for mat in ob.data.materials):
            assert mask is None, ob.name
            continue
        assert mask and mask.domain == "POINT" and mask.data_type == "FLOAT_COLOR", ob.name
        colors = field(mask.data, "color", 4)
        assert np.min(colors) > 0.55 and np.max(colors) <= 1 and np.all(colors[:, 3] == 1)
        for mat in ob.data.materials:
            shader, = [n for n in mat.node_tree.nodes if n.type == "BSDF_PRINCIPLED"]
            link, = shader.inputs["Base Color"].links
            assert link.from_node.label == ATTRIBUTE
        colored += 1
        vertices += len(colors)
    assert meshes == 667 and colored == 660
    return {"meshes_checked": meshes, "contact_meshes": colored, "contact_vertices": vertices,
            "new_uv_meshes": sum(map(len, parts.values())), "changed_material_slots": len(targets),
            "nonmanifold_edges": 0, "nonadjacent_face_intersections": 0}


def check_chart(ob, dg):
    key = ob.name
    mesh = ob.evaluated_get(dg).data
    points = np.array([ob.matrix_local @ v.co for v in mesh.vertices])[[l.vertex_index for l in mesh.loops]]
    source = np.array([t.uv for t in mesh.uv_layers[UV].data])
    source[:, 1] = 1 - source[:, 1]
    tiles, options = charts(ob, points)
    ids = np.linalg.norm(options - source[:, None, :], axis=2).argmin(axis=1)
    # The brass wrap uses three branches of one continuous tile.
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


def compare_color(data, blocks, primitive, sources, name):
    """Recompute contact values from the saved editable surfaces in module space."""
    attr = primitive["attributes"]
    pieces = sources.get(name)
    if name in CLEAR or not pieces or all(np.all(c == 1) for _, _, c in pieces):
        assert "COLOR_0" not in attr, name
        return 0, 0.0
    points = data["accessors"][attr["POSITION"]]
    positions = np.frombuffer(blocks[points["bufferView"]], "<f4").reshape(-1, 3)
    expected, distance = project(pieces, positions)
    color = data["accessors"][attr["COLOR_0"]]
    assert expected.tobytes() == blocks[color["bufferView"]], name
    assert distance.max() < 0.004, (name, distance.max())
    return len(positions), float(distance.max())


def grip_ink(data, blocks, mesh):
    """Ray test the exported strokes against the underlying curved panels on both sides."""
    def positions(name):
        p, = [p for p in mesh["primitives"] if data["materials"][p["material"]]["name"] == name]
        return local(read_batch(data, blocks, p, ("POSITION",))).reshape(-1, 3, 3)

    panel = positions("06 • Stock / polymer")
    ink = positions(PRINT)
    assert len(ink) == 410
    surface = tree(panel.reshape(-1, 3))
    samples = np.vstack((ink.reshape(-1, 3), ink.mean(1), ((ink + np.roll(ink, 1, axis=1)) / 2).reshape(-1, 3)))
    errors = []
    for side in (-1, 1):
        faces = ink[side * ink[:, 0, 1] > 0]
        assert len(faces) == 205 and np.all(side * faces[:, :, 1] > 0)
        for x, y, z in samples[side * samples[:, 1] > 0]:
            hit = surface.ray_cast(Vector((x, side * 0.3, z)), Vector((0, -side, 0)), 0.3)[0]
            assert hit is not None
            errors.append(side * (y - hit.y))
    assert len(errors) == 2870 and 0 < min(errors) < max(errors) < 0.0004, (min(errors), max(errors))
    return {"triangles_per_side": 205, "samples": len(errors),
            "min_offset": round(float(min(errors)), 8), "max_offset": round(float(max(errors)), 8)}


def compare_parts(data, blocks, p, pieces, pivot, dg, detail=False):
    keys = ("POSITION", "NORMAL")
    if "TEXCOORD_0" in p["attributes"]:
        keys += ("TEXCOORD_0",)
    actual = read_batch(data, blocks, p, keys)
    start = closed = 0
    for ob in pieces:
        if detail:
            check_chart(ob, dg)
            expected = corners(ob, (0, 0, 0), dg)
        else:
            expected = sample(ob, pivot, dg)
        values = actual[start:start + len(expected)]
        assert np.array_equal(values, expected), ob.name
        if ob.type == "MESH":
            check_piece(ob.name, values[:, :3])
            closed += 1
        start += len(expected)
    assert start == len(actual)
    return closed


def streams(primitive):
    keys = {primitive["indices"], *primitive["attributes"].values()}
    for target in primitive.get("targets", []):
        keys.update(target.values())
    return keys


def compare_glb(path, parts, legacy, poses):
    old, before = load_glb(MODELS / path.name.replace("_26", "_25"))
    new, after = load_glb(path)
    for key in ("scene", "scenes", "animations", "extensionsUsed"):
        assert old[key] == new[key]
    for key in ("images", "textures"):
        assert old[key] == new[key][:len(old[key])]
    for image in old["images"]:
        view = image["bufferView"]
        assert (before[view] != after[view]) == (image["name"] in REPAINT)
    for a, b in zip(old["nodes"], new["nodes"], strict=True):
        if a["name"] == "CSAW":
            a["extras"]["purpose"] = b["extras"]["purpose"]
        assert a == b
    trim_factors(old)
    pivot = {n["name"]: n.get("translation") for n in new["nodes"]}
    dg = bpy.context.evaluated_depsgraph_get()
    modules = groups()
    letters = sorted((o for o in modules[5].children if o.type == "FONT"), key=lambda o: o.name)
    untouched, changed = set(), set()
    updated, detailed, cleaned = set(), set(), set()
    preserved = closed = zeros = reversed_before = color_count = total = 0
    farthest = 0
    assist, window = [], []
    assist_names = {look[0] for look in ASSIST.values()}
    keys = ("POSITION", "NORMAL")
    art = {}
    for a, b in zip(old["meshes"], new["meshes"], strict=True):
        assert {**a, "primitives": b["primitives"]} == b
        group = b["name"]
        i = int(group[:2])
        bpy.context.scene.frame_set(FRAMES.get(i, 1))
        sources = collect(modules[i], dg)
        batches = triangles = tinted = 0
        for p, q in zip(a["primitives"], b["primitives"], strict=True):
            material = old["materials"][p["material"]]
            finish = new["materials"][q["material"]]
            name = material["name"]
            zone = p["extras"]["artZone"] if i == 7 else ""
            key = (i, name, zone)
            previous = read_batch(old, before, p, keys).astype(float)
            current = read_batch(new, after, q, keys).astype(float)
            zeros += zero_area(previous[:, :3])
            reversed_before += opposed(previous)
            assert not zero_area(current[:, :3]) and not opposed(current), (group, name)
            assert np.isfinite(current).all() and np.max(np.abs(np.linalg.norm(current[:, 3:], axis=1) - 1)) < 1e-5
            assert {**p, "material": q["material"], "attributes": q["attributes"]} == q
            assert all(q["attributes"][k] == v for k, v in p["attributes"].items())
            if i not in EXTRA and finish["name"] != PRINT:
                assert material == finish
            rebuilt = True
            if i in EXTRA:
                slot = (i, int(name[:2]))
                assert label(slot) == finish["name"] and slot not in detailed
                detailed.add(slot)
                closed += compare_parts(new, after, q, parts[slot], None, dg, detail=True)
            elif key in legacy:
                assert key not in updated
                updated.add(key)
                closed += compare_parts(new, after, q, legacy[key], pivot[group], dg)
            elif (i, name) in TEXT:
                cleaned.add((i, name))
                x, y, z = previous[:, :3].reshape(-1, 3, 3).transpose(1, 0, 2)
                keep = np.any(np.cross(y - x, z - x) != 0, axis=1)
                assert np.count_nonzero(~keep) == 6 and np.array_equal(previous[keep.repeat(3)], current)
            elif i == 5 and finish["name"] == PRINT:
                compare_parts(new, after, q, letters, pivot[group], dg)
            else:
                rebuilt = False
                preserved += 1
                untouched.update(streams(p))
            if rebuilt:
                changed.update(streams(p))
            if i == 2 and name in assist_names:
                assist.append(current[:, :3])
            if i == 2 and name.startswith("24 • Window /"):
                window.append(current[:, :3])
            count, distance = compare_color(new, after, q, sources, finish["name"])
            farthest = max(farthest, distance)
            color_count += count
            tinted += int(count > 0)
            triangles += len(current) // 3
            batches += 1
        if i == 5:
            lettering = grip_ink(new, after, b)
        assert tinted or i == 18
        art[group] = {"primitives": batches, "contact_primitives": tinted, "triangles": triangles}
        total += triangles
    bpy.context.scene.frame_set(1)
    assert detailed == parts.keys() and updated == legacy.keys() and cleaned == TEXT
    lite = "_Lite" in path.name
    assert len(art) == 22 and preserved == (146 if lite else 155) and not changed.intersection(untouched)
    assert closed == (238 if lite else 207) and len(assist) == len(ASSIST) and zeros == 12, (closed, len(assist), zeros)
    for i, acc in enumerate(old["accessors"]):
        if i not in changed:
            assert acc == new["accessors"][i]
            view = acc["bufferView"]
            assert before[view] == after[view]
    assert len(window) == 2
    cover = cover_frames(new, after, poses, window)
    assert not cover["cover_to_port"] and not cover["cover_to_receiver_excluding_hinge"]
    assert not cover["port_to_window"] and not cover["exposed_rays"]
    assert cover["port_to_receiver"] == 148
    hits = contact_frames(new, after, poses, assist)
    assert not any(hits.values()), hits
    return {"checked_triangles": total, "v25_zero_area": zeros, "zero_area": 0,
            "v25_nonpositive_normal_alignment": reversed_before, "nonpositive_normal_alignment": 0,
            "unchanged_primitive_geometry": preserved, "reprojected_primitives": len(detailed),
            "rebuilt_legacy_primitives": len(updated), "closed_meshes_checked": closed,
            "cross_chart_triangles": 0, "grip_ink": lettering, "contact_vertices": color_count,
            "max_transfer_distance": round(farthest, 8), "assist_contact_frames": hits,
            "cover_contact_frames": cover, "groups": art}


def main():
    if not bpy.app.background:
        raise RuntimeError("Use background Blender to avoid replacing the open document.")
    renders = ROOT / "renders"
    renders.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="review26-", dir=renders))
    proof = "--render" in sys.argv
    baseline, cuts, original, slots = snapshot(BASE)
    layers = original_layers()
    text = fonts()
    offsets = profile_offsets()
    if proof:
        proofs(out, "25")
    current, new_cuts, other, new_slots = snapshot(MODELS / "CSAW_26.blend")
    assert original == other and cuts == new_cuts
    assert layers == original_layers() and text == fonts()
    assert np.array_equal(current, baseline) and np.array_equal(offsets, profile_offsets())
    parts, legacy = extra_parts(), legacy_parts(groups())
    result = {
        "blender": bpy.app.version_string, "objects": len(original), "unchanged_base_meshes": 667,
        "unchanged_text": len(text), "unchanged_uv_layers": len(layers[0]), "unchanged_curves": len(layers[1]),
        "packed_png": packed_images(), "regraded_png": len(REPAINT), "scalar_materials": len(TRIM),
        "modules": len(current[0]), "cuts": len(cuts), "frames": len(current),
        "max_matrix_error": float(np.max(np.abs(current - baseline))),
        "source": check_scene(parts, slots, new_slots), "reimport": {},
    }
    if proof:
        proofs(out, "26")
    variants = [("", 757873), ("_Lite", 374761)]
    for suffix, count in variants:
        path = MODELS / f"CSAW_26{suffix}.glb"
        assert verify_model(path) == count
        if suffix:
            prepare(parts, reduce)
            process(legacy, simplify)
            legacy.update(retain_edges(groups()))
        report = compare_glb(path, parts, legacy, baseline)
        assert report["checked_triangles"] == count
        result["reimport"][path.name] = report
    for suffix, count in variants:
        path = MODELS / f"CSAW_26{suffix}.glb"
        report = result["reimport"][path.name]
        report.update(reimport(path, count, baseline, expected_images=42))
        report["compact"] = check_compact(offsets)
        report["subframes"] = check_subframes(path)
        report["cover_subframes"] = cover_subframes(path)
        if proof:
            proofs(out, "26-lite" if suffix else "26-full", imported=True)
    report = json.dumps(result, ensure_ascii=False, indent=2)
    (out / "checks26.json").write_text(report + "\n", encoding="utf-8", newline="\n")
    print(report, "\nVerified", out)


if __name__ == "__main__":
    main()
