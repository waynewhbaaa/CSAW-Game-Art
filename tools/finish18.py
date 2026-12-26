"""Generate the V18 exterior PBR atlas. Coordinates below are in Blender scene space and PNG texels."""
import numpy as np
from mathutils.bvhtree import BVHTree

from artwork import write_png
from finish16 import hairlines, noise
from finish17 import layers, ridges

OPTIC = "01_Red dot"
CAN = "09_SureFire RC2"
GLASS = "R4 • low tint glass"
SHELL = "RC2 • ceramic shell"
MAPS = ("CoatColor", "CoatFinish", "CoatNormal")
SIZE = 2048


# Separate projections for exposed surfaces. In particular, the side cap cannot imprint its
# silhouette on the tube or the control shoulder behind it. All other axes use neutral grain.
TUBE = "R4 • single piece tube"
BASE = "R4 • scalloped saddle"
# names, axis, sign, center in the projection plane, density, atlas rectangle
PANELS = (
    ((TUBE,), 1, 1, (0.005, 0.7326), 958, (0, 1024, 848, 320)),
    ((TUBE,), 1, -1, (0.005, 0.7326), 958, (848, 1024, 848, 320)),
    ((BASE,), 1, 1, (0.031, 0.476), 934, (0, 1344, 544, 280)),
    ((BASE,), 1, -1, (0.031, 0.476), 934, (544, 1344, 544, 280)),
    (("R4 • dished cap face", "R4 • center face"), 1, 1, (-0.0144, 0.7326), 1030, (1088, 1344, 320, 320)),
    (("R4 • chamfered touch key", "R4 • silicone carrier"), 2, 1, (-0.047, 0), 825, (1408, 1344, 288, 150)),
    (("R4 • top plane",), 2, 1, (0.1926, 0), 1070, (1408, 1494, 144, 162)),
    (("R4 • dial coin face", "R4 • windage cap"), 1, 1, (0.195, 0.7326), 934, (1552, 1494, 144, 162)),
)


def projection(panel, x, y, z):
    _, axis, _, (a, b), scale, (u, v, w, h) = panel
    return (u + w / 2 + scale * (x - a), v + h / 2 - scale * ((z if axis == 1 else y) - b))


def details(ob):
    name = ob.name.split(".")[0]
    return [panel for panel in PANELS if name in panel[0]]


def charts(ob, points):
    """UV candidates in glTF's upper-left convention. Keep broad opposing sides independent."""
    x, y, z = points.T
    if ob.name.startswith(GLASS):
        cy = 576 if ob.name.endswith(".001") else 192
        options = [(1856 + 1500 * y, cy - 1500 * (z - 0.7326)),
                   (1790 + 980 * (np.abs(x) - 0.34), 893 - 950 * (z - 0.7326)),
                   (1930 + 980 * (np.abs(x) - 0.34), 893 + 950 * y)]
    elif ob.parent.name == OPTIC:
        u = 424 + 970 * (x - 0.005)
        v = 1044 + 920 * (0.962 - z)
        options = [(1856 + 820 * y, v), (1408 + 562 * (x - 0.005), 548 + 686 * (0.962 - z)),
                   (u, 1840 + 870 * y)]
        options.extend(projection(panel, x, y, z) for panel in details(ob))
    elif ob.name == SHELL:
        u = 32 + 1088 * (x + 4.33) / 1.32
        v = 512 + (480 / np.pi) * np.arctan2(y, z)
        # Extra copies for the seam on the underside. Unwrap entire polygons together.
        options = [(1408 + 1170 * y, 768 - 1170 * z), (u, v), (u, v + 960), (u, v - 960)]
    elif ob.name in {"RC2 • face", "RC2 • end shadow", "RC2 • scalloped bezel", "RC2 • center ring"}:
        options = [(1408 + 1170 * y, 256 - 1170 * z),
                   (1640 + 1240 * (x + 4.36), 1852 - 890 * z),
                   (1750 + 1240 * (x + 4.36), 1852 + 890 * y)]
    else:
        u = 876 + 1210 * (x + 3.025)
        options = [(1408 + 1170 * y, 768 - 1040 * z),
                   (u, 1864 - 845 * z), (u + 358, 1852 + 890 * y)]
    return np.stack([np.column_stack(pair) for pair in options], axis=1) / SIZE


def project(ob, points, normals):
    options = charts(ob, points)
    index = np.abs(normals).argmax(axis=1)
    if ob.name == SHELL:
        radial = np.abs(normals[:, 0]) < 0.71
        centers = np.array([ob.matrix_world @ p.center for p in ob.data.polygons])
        centers = np.repeat(centers, [p.loop_total for p in ob.data.polygons], axis=0)
        index[radial] = 1
        angle = np.arctan2(points[:, 1], points[:, 2])
        seam = radial & (np.abs(angle - np.arctan2(centers[:, 1], centers[:, 2])) > np.pi)
        index[seam] = np.where(centers[seam, 1] > 0, 2, 3)
    elif ob.parent.name == OPTIC and options.shape[1] > 3:
        centers = np.array([ob.matrix_world @ p.center for p in ob.data.polygons])
        centers = np.repeat(centers, [p.loop_total for p in ob.data.polygons], axis=0)
        for i, (_, axis, sign, *_) in enumerate(details(ob), 3):
            select = (index == axis) & (normals[:, axis] * sign > 0.64)
            if ob.name in {TUBE, BASE}:
                select &= centers[:, 1] * sign > 0
            index[select] = i
    uv = options[np.arange(len(points)), index].astype("<f4")
    assert 0 < uv.min() and uv.max() < 1, (ob.name, uv.min(axis=0), uv.max(axis=0))
    return uv


def export_uv(ob, points, interpolated):
    """Keep the chart chosen in Blender and remove modifier interpolation error."""
    options = charts(ob, points)
    delta = np.linalg.norm(options - interpolated[:, None, :], axis=2)
    assert delta.min(axis=1).max() * SIZE < 10, (ob.name, delta.min(axis=1).max() * SIZE)
    return options[np.arange(len(points)), delta.argmin(axis=1)]


def shell_map():
    """A continuous matte wrap with very fine circumferential variation and polished ends."""
    shape = (1024, 1152)
    y, x = np.indices(shape, dtype=np.float32) + 0.5
    rng = np.random.default_rng(1801)

    def wrap(a):
        # Repeat exactly across both edges, including the gutters used by lower mips.
        a[:64] = a[960:]
        return a

    grain = wrap(rng.standard_normal(shape).astype(np.float32))
    peen = wrap(noise(rng, shape, 1.85, 1.8))
    pore = np.minimum(0, grain + 1.44)
    speckle = 0.50 * grain + 0.71 * peen + 0.26 * pore
    # Blend the low-frequency fields at the join instead of mirroring them.
    def field(sx, sy):
        a = noise(rng, (shape[0] + 200, shape[1]), sx, sy)
        t = np.clip((y[:200] - 64) / 130, 0, 1)
        t = t * t * (3 - 2 * t)
        a[:200] = t * a[:200] + (1 - t) * a[960:1160]
        return a[:1024]

    variation = field(48, 41)
    faint = field(3.2, 94)
    brush = field(0.85, 24)
    scuff = wrap(hairlines(rng, shape))
    offset = np.minimum(np.abs(x - 32), np.abs(1120 - x))
    rim = np.exp(-(offset / 3.5)**2) * np.clip(1 + 0.25 * variation + 0.2 * peen, 0, 1.5)
    near = np.exp(-(offset / 27)**2)
    tint = np.exp(-np.maximum(0, x - 32) / 130)
    shade = (2.45 * speckle + 0.83 * variation + 0.37 * brush + 0.34 * faint
             + 8.5 * rim + 1.6 * near + 6 * scuff)
    rough = 142 + 8 * speckle + 4 * variation + 2.6 * faint + 1.7 * brush - 30 * rim - 24 * scuff
    height = 0.076 * speckle + 0.015 * brush - 0.045 * scuff
    color, finish, normal = layers((43, 44, 47), shade, rough, 133 + 39 * rim, height)
    color += tint[..., None] * np.array([1.85, 0.4, -1.2])
    return color, finish, normal


def metal(shape, seed, part, depth=None):
    """Curvature controls gentle edge polish, never the direction of illumination."""
    rng = np.random.default_rng(seed)
    y, x = np.indices(shape, dtype=np.float32) + 0.5
    grain = rng.standard_normal(shape).astype(np.float32)
    fleck = noise(rng, shape, 1.8, 1.9)
    haze = noise(rng, shape, 25, 23)
    speckle = 0.48 * grain + 0.77 * fleck
    scratches = hairlines(rng, shape)
    high, low, dx, dy = ridges(depth) if depth is not None else (0, 0, 0, 0)
    polish = high * np.clip(0.78 + 0.26 * haze + 0.18 * fleck, 0.16, 1.32)
    color = (41, 43, 46)
    shade = 2.2 * speckle + 0.7 * haze + 10.8 * polish - 5.3 * low + 6 * scratches
    rough = 137 + 6.5 * speckle + 4.1 * haze - 26 * polish + 5 * low - 18 * scratches
    metallic = 137 + 26 * polish + 14 * scratches
    height = 0.046 * speckle * (1 - 0.29 * high) - 0.05 * scratches
    if part == "buttons":
        height *= 1.68
        rough += 36
    if part == "dial":
        radius = np.hypot(x - 160, y - 160)
        inside = np.clip((138 - radius) / 5, 0, 1)
        turn = np.sin(radius * 2.55 + 0.27 * fleck) * inside
        rough += 3 * turn + 7.5 * inside
        height += 0.012 * turn
        shade += 0.5 * turn - 2.2 * inside
    if part == "collar":
        color = (48, 49, 52)
        rough -= 11
        metallic += 41
        height += 0.019 * noise(rng, shape, 1.05, 8)
    if part == "face":
        # Independent shades for the recessed disk, inner lip and scalloped rim.
        r = np.hypot(x - 256, y - 256)
        shadow = np.clip((66 - r) / 9, 0, 1)
        crown = np.exp(-((r - 68) / 10)**4)
        roll = np.exp(-((r - 199) / 4)**2)
        border = np.clip((r - 182) / 22, 0, 1)
        turn = np.sin(r * 2.19 + 0.19 * grain)
        shade += 14 * crown + 7 * border - 8 * roll - 21 * shadow + 0.92 * turn
        rough += 29 - 23 * crown - 19 * border + 24 * shadow + 3.2 * turn
        metallic += 69 + 21 * crown - 25 * border
        metallic = metallic * (1 - shadow) + 252 * shadow
        shade += 21 * np.exp(-((r - 55) / 3.5)**2) - 7 * np.exp(-((r - 183) / 13)**2)
        height += 0.021 * turn - 0.26 * roll + 0.44 * crown
        height += 0.65 * np.exp(-((r - 186) / 13)**2)
    return layers(color, shade, rough, metallic, height, 0.31 * dx, 0.31 * dy)


def glass(rear):
    """A soft gradient and shallow, curved tangent normals. Reflections come from scene lights."""
    y, x = np.indices((384, 384), dtype=np.float32) + 0.5
    u, v = (x - 192) / 164, (y - 192) / 164
    r = np.hypot(u, v)
    edge = np.clip(r**2.4, 0, 1)
    halo = np.exp(-((r - 0.93) / 0.10)**2)
    if rear:
        color = (27, 41, 48) + edge[..., None] * np.array([12, 27, 30])
        color += halo[..., None] * np.array([16, 19, 9])
    else:
        color = (73, 27, 25) + edge[..., None] * np.array([105, 8, 5])
        color += halo[..., None] * np.array([32, 29, 9])
    finish = np.stack([np.full_like(r, 255), 29 - 10 * edge, 123 + 63 * edge], axis=-1)
    curve = (0.14 if rear else 0.26) * (1 + 0.12 * edge)
    normal = np.stack([curve * u, -curve * v, np.ones_like(r)], axis=-1)
    normal /= np.linalg.norm(normal, axis=-1, keepdims=True)
    return color, finish, (normal + 1) * 127.5


def depth_map(objects, dg, panel):
    """Measure each exposed face by itself. Keep the intervals independent of studio lighting."""
    names, axis, sign, _, scale, (u0, v0, w, h) = panel
    points, faces = [], []
    for ob in objects:
        if ob.name.split(".")[0] not in names:
            continue
        ev = ob.evaluated_get(dg)
        m = ev.data
        k = len(points)
        points.extend(ev.matrix_world @ v.co for v in m.vertices)
        faces.extend(tuple(k + i for i in t.vertices) for t in m.loop_triangles)
    pts = np.array(points)
    u, v = projection(panel, *pts.T)
    d = scale * pts[:, axis] * sign
    uvz = np.column_stack((u - u0, v - v0, d - d.min() + 28))
    cast = BVHTree.FromPolygons(uvz, faces, all_triangles=True).ray_cast
    samples = np.fromiter((cast((i + 0.5, j + 0.5, 980), (0, 0, -1), 980)[3] or 980
                           for j in range(h) for i in range(w)), np.float32, count=h * w)
    return 980 - samples.reshape(h, w)


def make_maps(folder, objects, dg):
    maps = [np.full((SIZE, SIZE, 3), rgb, np.uint8)
            for rgb in ((41, 43, 46), (255, 137, 137), (128, 128, 255))]

    def tile(x, y, values):
        for pixels, value in zip(maps, values, strict=True):
            h, w = value.shape[:2]
            pixels[y:y+h, x:x+w] = np.clip(np.rint(value), 0, 255).astype(np.uint8)

    tile(0, 0, shell_map())
    tile(1664, 0, glass(False))
    tile(1664, 384, glass(True))
    tile(1152, 0, metal((512, 512), 1802, "face"))
    tile(1152, 512, metal((512, 512), 1803, "grain"))
    tile(848, 1656, metal((392, 992), 1804, "collar"))
    tile(1696, 1024, metal((632, 352), 1805, "grain"))
    tile(0, 1664, metal((384, 848), 1806, "grain"))
    for i, panel in enumerate(PANELS):
        x, y, w, h = panel[-1]
        part = {4: "dial", 5: "buttons"}.get(i, "housing")
        depth = depth_map(objects, dg, panel)
        tile(x, y, metal((h, w), 1810 + i, part, depth))
    for name, pixels in zip(MAPS, maps):
        if name != MAPS[2]:
            pixels = pixels.reshape(SIZE // 2, 2, SIZE // 2, 2, 3).mean(axis=(1, 3))
        write_png(folder / (name + ".png"), pixels)
