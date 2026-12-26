"""Inspect the V26 sliding artwork from the original cuts and extreme review angles."""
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
from contact26 import directions, field
from ensemble26 import MODELS, groups
from finish24 import PORT, UPPER
from review14 import render
from review16 import read_batch
from review21 import tree
from review24 import intersections, local
from window24 import LOOKS

SAMPLES = 4 * 551 + 1
PROBE = 258


def include(group, name):
    # Use the same shell as review24. Test the other objects as occluders in the full scene.
    return group != UPPER or (not name.startswith("24 • Hinge /") and (group, name[:2]) not in LOOKS)


def source_points(group):
    dg = bpy.context.evaluated_depsgraph_get()
    inverse = group.matrix_world.inverted()
    parts = []
    for ob in group.children_recursive:
        if ob.type != "MESH" or ob.hide_render or not include(group.name, ob.data.materials[0].name):
            continue
        obj = ob.evaluated_get(dg)
        matrix = np.asarray(inverse @ obj.matrix_world)
        xyz = field(obj.data.vertices, "co", 3) @ matrix[:3, :3].T + matrix[:3, 3]
        parts.append(xyz[field(obj.data.loop_triangles, "vertices", 3, np.int32).ravel()])
    return np.vstack(parts)


def exported_points(data, blocks, group):
    mesh, = [m for m in data["meshes"] if m["name"] == group]
    parts = [read_batch(data, blocks, p, ("POSITION",)) for p in mesh["primitives"]
             if include(group, data["materials"][p["material"]]["name"])]
    return local(np.vstack(parts))


def sample_transforms(start, cameras=None):
    scene = bpy.context.scene
    modules = groups()
    matrices = np.empty((SAMPLES, 2, 4, 4))
    cuts = set()
    for n in range(SAMPLES):
        scene.frame_set(n // 4 + start, subframe=n % 4 / 4)
        matrices[n] = [np.asarray(modules[i].matrix_world) for i in (2, 20)]
        if cameras is not None:
            cam = scene.camera
            assert cam.data.type == "ORTHO"
            cuts.add(cam.name)
            cameras[n] = np.asarray(cam.matrix_world)[:3, 2]
    if cameras is not None:
        assert len(cuts) == 13
    scene.frame_set(start)
    return matrices


def boundary(port, shell, transforms):
    """Cache the moving edge samples by pose, keeping the time index for the camera check."""
    fixed = shell.reshape(-1, 3, 3)
    lo, hi = fixed.min(axis=1), fixed.max(axis=1)
    unique, keys = np.unique(transforms, axis=0, return_inverse=True)
    samples = []
    for transform in unique:
        xyz = port @ transform[:3, :3].T + transform[:3, 3]
        near = ((lo <= xyz.max(axis=0) + 1e-6) & (hi >= xyz.min(axis=0) - 1e-6)).all(axis=1)
        moving, obstacle = xyz.reshape(-1, 3, 3), fixed[near]
        pairs = tree(xyz).overlap(tree(obstacle.reshape(-1, 3))) if near.any() else []
        if not pairs:
            samples.append(None)
            continue
        i, j = np.asarray(pairs).T
        a, b = moving[i], obstacle[j]
        points = np.vstack((intersections(a, b), intersections(b, a)))
        assert len(points)
        samples.append(np.unique(points.round(6), axis=0))
    return [samples[i] for i in keys.ravel()]


def unobstructed(bvh, points, axis):
    starts = points + axis * 1.5e-5
    return [i for i, p in enumerate(starts) if bvh.ray_cast(p, axis)[0] is None]


def oblique(bvh, points, matrix):
    """Probe one representative pose. Check the whole assembly before flagging a sightline."""
    scene = bpy.context.scene
    dg = bpy.context.evaluated_depsgraph_get()
    shots = []
    total = 0
    for i, axis in enumerate(directions(256)):
        direction = matrix[:3, :3] @ np.asarray(axis)
        direction /= np.linalg.norm(direction)
        visible = []
        for idx in unobstructed(bvh, points, np.asarray(axis)):
            p = matrix[:3, :3] @ points[idx] + matrix[:3, 3]
            hit, coord, *_ = scene.ray_cast(dg, Vector(p + direction * 10), Vector(-direction), distance=10.01)
            if not hit or np.dot(np.asarray(coord) - p, direction) <= 2e-5:
                visible.append(p)
        if visible:
            shots.append((str(i), tuple(np.mean(visible, axis=0)), tuple(direction), 0.63, 880, 640))
            total += len(visible)
    return shots, total


def inspect(matrices, cameras, port, shell, start):
    inverse = np.linalg.inv(matrices[:, 0])
    contacts = boundary(port, shell, inverse @ matrices[:, 1])
    frames = sum(p is not None for p in contacts[::4])
    between = sum(p is not None for p in contacts) - frames
    assert (frames, between) == (148, 440), (frames, between)
    bvh = tree(shell)
    rays = 0
    for n, pts in enumerate(contacts):
        if pts is None:
            continue
        axis = inverse[n, :3, :3] @ cameras[n]
        axis /= np.linalg.norm(axis)
        assert not unobstructed(bvh, pts, axis), n / 4 + 1
        rays += len(pts)
    n = (PROBE - 1) * 4
    bpy.context.scene.frame_set(start + PROBE - 1)
    shots, visible = oblique(bvh, contacts[n], matrices[n, 0])
    assert rays > 0
    return shots, {"frames_with_overlap": frames, "inbetweens_with_overlap": between,
                   "authored_camera_rays": rays, "unblocked_in_cuts": 0, "probe_frame": PROBE,
                   "probe_directions": 256, "unblocked_probe_rays": visible,
                   "angles_for_visual_review": [int(shot[0]) for shot in shots]}


def main():
    if not bpy.app.background:
        raise RuntimeError("Use background Blender to avoid replacing the open document.")
    folder = ROOT / "renders"
    folder.mkdir(exist_ok=True)
    out = Path(tempfile.mkdtemp(prefix="sight26-", dir=folder))
    source = MODELS / "CSAW_26.blend"
    bpy.ops.wm.open_mainfile(filepath=str(source), use_scripts=False)
    cameras = np.empty((SAMPLES, 3))
    matrices = sample_transforms(1, cameras)
    art = groups()
    result = {}
    shots, result[source.name] = inspect(matrices, cameras, source_points(art[20]), source_points(art[2]), 1)
    if shots and "--render" in sys.argv:
        render(out, "edge", shots=shots)
    for suffix in ("", "_Lite"):
        path = MODELS / f"CSAW_26{suffix}.glb"
        data, blocks = load_glb(path)
        bpy.ops.wm.read_factory_settings(use_empty=True)
        bpy.ops.import_scene.gltf(filepath=str(path), import_pack_images=True)
        imported = sample_transforms(0)
        assert np.max(np.abs(imported[::4] - matrices[::4])) < 1e-5
        _, result[path.name] = inspect(imported, cameras, exported_points(data, blocks, PORT),
                                       exported_points(data, blocks, UPPER), 0)
    report = json.dumps(result, indent=2)
    (out / "sight26.json").write_text(report + "\n", encoding="utf-8", newline="\n")
    print(report, "\nVerified", out)


if __name__ == "__main__":
    main()
