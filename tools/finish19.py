"""Surface atlas for the V19 foregrip and remote. Coordinates are Blender artwork units and texels."""
import numpy as np

from artwork import write_png
from finish16 import hairlines, noise, soften
from finish17 import layers, ridges
from finish18 import depth_map, projection

GRIP = "15_Angled foregrip"
LEAD = "16_Remote lead"
PAD = "17_Pressure switch"
WIRE = "Lead • curved remote wire"
FRAME = "AFG • continuous open brace"
RIBS = "Switch • ribbed rubber"
MAPS = ("TouchColor", "TouchFinish", "TouchNormal")
SIZE = 2048

# Sample the two exposed faces separately. Keep the smaller overlays off the frame's height field.
# (objects, depth axis, direction, centre, density, texture rectangle)
PANELS = (
    ((FRAME,), 1, 1, (-1.70, -0.466), 1000, (0, 0, 1408, 640)),
    ((FRAME,), 1, -1, (-1.70, -0.466), 1000, (0, 640, 1408, 640)),
    (("Remote • collar",), 2, 1, (-0.9342, 0), 1380, (1408, 0, 640, 320)),
    (("Switch • center pad", RIBS), 2, 1, (-0.9186, 0), 2060, (1408, 320, 640, 320)),
    (("AFG • lower shoulder",), 1, 1, (-1.6358, -0.5214), 1390, (1408, 960, 640, 512)),
)
# Keep a complete turn plus matching gutters for texture filtering on the Bezier sheath.
WIRE_TILE = (64, 1832, 1920, 192)


def piece(ob):
    return ob.name.split(" • ")[-1].split(".")[0]


def panels(ob):
    return [p for p in PANELS if ob.name.split(".")[0] in p[0]]


def charts(ob, points):
    """Return candidate projections in glTF's upper-left convention."""
    x, y, z = points.T
    k = piece(ob)
    if ob.parent.name == GRIP:
        u = 704 + 1000 * (x + 1.7)
        v = 1440 - 1000 * y
        # Use a separate, uniformly grained field for the inner walls and small trim.
        options = [(704 + 990 * (z + 0.46), v), (u, 1440 - 1020 * (z - ob.matrix_world.translation.z)),
                   (u, v)]
        if k in {"heel seam", "lower shoulder"}:
            options[1] = (u, 1440 - 675 * (z + 0.506))
        elif ob.name == FRAME:
            options[1] = (u, 1440 - 435 * (z + 0.466))
        if k in {"front land", "front insert", "traction land", "lower insert"}:
            # Both runs use the same fine cross-grain, with the lower one turned down the slope.
            sloped = k in {"traction land", "lower insert"}
            along = (x + 1.61) * 0.825 - (z + 0.61) * 0.565 if sloped else x + 2.0927
            options.append((1728 + 1450 * along, 800 - 1120 * y))
    else:
        u = 704 + 1330 * (x + 1.033)
        v = 1704 - 1090 * (z - ob.matrix_world.translation.z)
        options = [(1728 + 1170 * y, 1580 - 1260 * (z - 0.414)), (u, v),
                   (1658 + 970 * (x - ob.matrix_world.translation.x),
                    1640 - 1140 * (y - ob.matrix_world.translation.y))]
        if k in {"plug", "strain relief", "tapered sleeve"}:
            options[0] = (1728 + 1170 * y, 1600 - 1260 * (z - 0.53))
        if k == "dark lens":
            options.append((1976 + 3270 * (x + 1.0962), 1736 - 3270 * y))
    options.extend(projection(panel, x, y, z) for panel in panels(ob))
    return np.stack(options, axis=1).transpose(2, 1, 0) / SIZE


def project(ob, points, normals):
    candidates = charts(ob, points)
    primary = np.abs(normals).argmax(axis=1)
    k = piece(ob)
    if k in {"front land", "front insert", "traction land", "lower insert"}:
        primary[normals[:, 2] < -0.48] = 3
    elif k == "dark lens":
        primary[normals[:, 2] > 0.66] = 3
    else:
        for i, (_, axis, sign, *_) in enumerate(panels(ob), 3):
            use = (primary == axis) & (normals[:, axis] * sign > 0.64)
            if ob.name == FRAME:
                use &= points[:, 1] * sign > 0
            if k == "lower shoulder":
                use = (primary == 1) & (normals[:, 1] * np.sign(ob.matrix_world.translation.y) > 0.64)
            primary[use] = i
    uv = candidates[np.arange(len(points)), primary].astype("<f4")
    assert uv.min() > 0 and uv.max() < 1, (ob.name, uv.min(axis=0), uv.max(axis=0))
    return uv


def export_uv(ob, points, interpolated):
    """Keep each chart selected in Blender, removing tiny bevel interpolation errors."""
    options = charts(ob, points)
    choice = np.linalg.norm(options - interpolated[:, None, :], axis=2).argmin(axis=1)
    return options[np.arange(len(points)), choice]


def wire_uv(ob, points, interpolated):
    """Use the native length and circumference coordinates of the live curve."""
    x, y, w, h = WIRE_TILE
    uv = interpolated * (w, h) + (x, y)
    # Blender maps each closed cap to a line. Give its hidden triangles a small circular island.
    faces = ob.data.bevel_resolution * 2 + 4
    cap = 3 * (faces - 2)
    for i in (0, 1):
        idx = slice(cap * i, cap * (i + 1))
        yz = points[idx, 1:]
        uv[idx] = (x + w * i, y + h / 2) + (yz - yz.mean(axis=0)) * (800, -800)
    return uv / SIZE


def rim_distance(depth, radius=18):
    """Short chamfer distance on the silhouette, including the inside of the triangular opening."""
    dist = np.where(depth > 0, np.float32(radius + 1), np.float32(0))
    for _ in range(radius):
        ortho = np.minimum(np.roll(dist, 1, 0), np.roll(dist, -1, 0))
        diag = np.minimum(np.roll(ortho, 1, 1), np.roll(ortho, -1, 1))
        side = np.minimum(np.roll(dist, 1, 1), np.roll(dist, -1, 1))
        dist = np.minimum(dist, np.minimum(np.minimum(side, ortho) + 1, diag + np.float32(1.4142)))
    return soften(dist, 2)


def ring(x, y, width, height, radius, stroke):
    """A fine pressed line around a rounded panel."""
    a, b = np.abs(x) - width / 2 + radius, np.abs(y) - height / 2 + radius
    d = np.hypot(np.maximum(a, 0), np.maximum(b, 0)) + np.minimum(np.maximum(a, b), 0) - radius
    return np.exp(-(d / stroke)**2)


def field(shape, seed, kind, depth=None):
    rng = np.random.default_rng(seed)
    y, x = np.indices(shape, dtype=np.float32) + 0.5
    x -= shape[1] / 2
    y -= shape[0] / 2
    grain = rng.standard_normal(shape, dtype=np.float32)
    pores = noise(rng, shape, 2.2, 2.3)
    coarse = noise(rng, shape, 4.7, 4.5)
    cloud = noise(rng, shape, 16, 18)
    wash = noise(rng, shape, 76, 68)
    high, low, dx, dy = ridges(depth) if depth is not None else (0, 0, 0, 0)
    polish = high * np.clip(0.85 + 0.28 * cloud + 0.1 * pores, 0.18, 1.5)
    marks = hairlines(rng, shape) * np.clip(0.42 + 0.24 * wash + 0.65 * high, 0, 1.25)
    texture = 0.51 * grain + 0.86 * pores + 0.32 * coarse
    relief = 0.097 * texture * (1 - 0.43 * high) + 0.032 * coarse + 0.019 * cloud
    relief -= 0.064 * marks
    shade = 2.48 * texture + 0.7 * cloud + 0.88 * wash + 10.8 * polish - 5 * low + 6 * marks
    rough = 161 + 6.6 * texture + 4 * wash + 3 * cloud - 26 * polish + 8 * low - 14 * marks
    rgb = (38, 41, 44)
    if kind == "frame":
        d = rim_distance(depth)
        # A narrow seat just inside the opening, with a satin lip. Suppress it over the deep cuts.
        line = np.exp(-((d - 12.5) / 1.38)**2) * np.clip((depth - depth.max() + 7) / 4, 0, 1)
        bevel = np.exp(-((d - 9.7) / 2.25)**2)
        relief -= line * 0.38
        shade += 4.2 * bevel - 6.4 * line
        rough += 10 * line - 13 * bevel
        # A shallow round molding witness on the heel. Keep the grain inside the impression.
        radius = np.hypot(x - 263, y - 220)
        edge = np.exp(-((radius - 21) / 1.45)**2)
        inner = np.clip((20.5 - radius) / 2.8, 0, 1)
        relief -= 0.34 * edge + 0.18 * inner
        shade -= 5 * edge + 2.4 * inner
        rough += 11 * edge - 7 * inner
    elif kind == "inner":
        # A broken center seam running along the inside of the molded frame.
        seam = np.exp(-((y + 0.12 * cloud) / 1.06)**2) * np.clip(0.76 + 0.2 * wash, 0.25, 1)
        relief += 0.17 * seam
        shade += 3.8 * seam
        rough -= 10 * seam
    elif kind == "shoulder":
        line = np.exp(-((rim_distance(depth) - 11) / 1.65)**2)
        relief -= 0.35 * line
        shade -= 6 * line
        rough += 7 * line
    elif kind == "tread":
        # Break the long reflected band at the rounded ends of each serration.
        edge = np.exp(-((np.abs(y) - 118) / 10)**2)
        pores = np.minimum(0, coarse + 0.38 * pores + 0.62)
        seam = np.exp(-((y + 0.1 * coarse) / 1.1)**2)
        relief += 0.097 * pores + 0.14 * seam
        shade += 3.1 * pores + 6.4 * edge + 3.3 * seam
        rough += 6 + 8 * pores - 24 * edge - 9 * seam
        rgb = (34, 37, 40)
    elif kind == "collar":
        line = ring(x, y, 548, 246, 37, 1.62)
        eye = np.hypot(x + 223.56, y)
        well = np.exp(-((eye - 42) / 2)**2)
        relief = 0.71 * relief - 0.39 * line - 0.44 * well
        shade += 1.6 - 7 * line - 7 * well
        rough -= 14 - 13 * line - 9 * well
        rgb = (42, 44, 47)
    elif kind == "pad":
        # The moving ribs have a finer skin on their crests and slightly burnished centres.
        top = np.clip((depth - depth.max() + 12) / 9, 0, 1)
        wear = np.exp(-((x / 149)**2 + (y / 76)**2)) * top
        line = ring(x, y, 534, 228, 54, 1.6) * (1 - top)
        pebble = np.minimum(0, coarse + 0.4 * pores + 0.42)
        relief += 0.125 * pebble - 0.46 * line
        relief *= 1 - 0.41 * wear
        shade += 3.7 * pebble + 3.8 * wear - 6.2 * line - 2.4 * (1 - top)
        rough += 27 - 31 * wear - 12 * top + 8 * line
        rgb = (33, 35, 37)
    elif kind == "case":
        relief *= 0.71
        rough -= 12
    return layers(rgb, shade, rough, 255, relief, 0.38 * dx, 0.38 * dy)


def jacket():
    """A soft extrusion grain along the cable. Repeat across its circumference, even in the gutters."""
    _, y0, _, h = WIRE_TILE
    shape = (h, SIZE)
    rng = np.random.default_rng(1928)
    y, x = np.indices(shape, dtype=np.float32) + 0.5
    grain = rng.standard_normal(shape, dtype=np.float32)
    streak = noise(rng, shape, 34, 1.55)
    cloud = noise(rng, shape, 48, 11)
    fleck = noise(rng, shape, 2.6, 2.3)
    joint = np.exp(-((y - 106) / 1.6)**2)
    # Blend both sides of the noise at the join before differentiating the normal map.
    t = np.clip(np.minimum(y, h - y) / 18, 0, 1)
    for field_map in (streak, cloud, fleck):
        field_map *= t
        field_map += (1 - t) * np.roll(field_map, h // 2, axis=0)
    shade = 0.9 * grain + 1.02 * streak + 0.68 * cloud + 0.82 * fleck + 3.5 * joint
    rough = 134 + 3 * grain + 5 * streak + 6 * cloud + 3 * fleck - 9 * joint
    height = 0.028 * grain + 0.041 * streak + 0.037 * fleck + 0.13 * joint
    rows = (np.arange(1808, SIZE) - y0) % h
    return layers((29, 32, 35), shade[rows], rough[rows], 255, height[rows])


def window():
    """The unlit status window stays dark. The original animation supplies the red light."""
    y, x = (np.indices((144, 144), np.float32) + 0.5 - 72) / 54
    r = np.hypot(x, y)
    ring = np.exp(-((r - 0.81) / 0.075)**2)
    core = np.exp(-(r / 0.62)**2)
    color = (20, 15, 16) + ring[..., None] * (12, 6, 6) + core[..., None] * (28, 6, 5)
    _, finish, normal = layers((0, 0, 0), r, 49 + 33 * ring, 170, 0 * r, -0.24 * x, 0.24 * y)
    return color, finish, normal


def make_maps(folder, objects, dg):
    maps = [np.full((SIZE, SIZE, 3), rgb, np.uint8)
            for rgb in ((40, 43, 46), (255, 156, 255), (128, 128, 255))]

    def tile(x, y, values, depth=None):
        if depth is not None:
            # Drop noise outside the actual island. Retain 31 texels of grain for filtering.
            used = depth > 0
            for axis in (0, 1):
                for n in (1, 2, 4, 8, 16):
                    used |= np.roll(used, n, axis) | np.roll(used, -n, axis)
        for pixels, value in zip(maps, values, strict=True):
            h, w = value.shape[:2]
            target = pixels[y:y+h, x:x+w]
            pixels8 = np.clip(np.rint(value), 0, 255).astype(np.uint8)
            if depth is None:
                target[:] = pixels8
            else:
                target[used] = pixels8[used]

    parts = ("frame", "frame", "collar", "pad", "shoulder")
    for i, panel in enumerate(PANELS):
        x, y, w, h = panel[-1]
        depth = depth_map(objects, dg, panel)
        tile(x, y, field((h, w), 1900 + i, parts[i], depth), depth)
    tile(0, 1280, field((320, 1408), 1910, "inner"))
    tile(1408, 640, field((320, 640), 1911, "tread"))
    tile(0, 1600, field((208, 1408), 1912, "case"))
    tile(1408, 1472, field((336, 640), 1913, "case"))
    tile(1904, 1664, window())
    tile(0, 1808, jacket())
    for name, pixels in zip(MAPS, maps):
        if name != MAPS[2]:
            pixels = pixels.reshape(SIZE // 2, 2, SIZE // 2, 2, 3).mean(axis=(1, 3))
        write_png(folder / (name + ".png"), pixels)
