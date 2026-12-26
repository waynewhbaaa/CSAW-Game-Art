"""Original molded, rubber and pressed-metal surfaces for the V17 game artwork."""
import numpy as np
from mathutils.bvhtree import BVHTree

from artwork import write_png
from finish16 import hairlines, noise, soften

MAG = "04_Magazine"
STOCK = "07_Stock"
SHELL = "Magazine • formed shell"
PAD = "CTR • rubber shoulder pad"
INSET = "CTR • recessed heel pattern"
MAPS = ("PatinaColor", "PatinaFinish", "PatinaNormal")
SIZE = 2048


def charts(ob, points):
    """Orthogonal charts in PNG pixels. Pack the two sides separately for independent wear."""
    x, y, z = points.T
    if ob.name in {PAD, INSET}:
        options = [(1224 + 790 * y, 856 + 790 * (0.226 - z)),
                   (1504 + 600 * (x - 3.923), 856 + 735 * (0.226 - z)),
                   (920 + 600 * (x - 3.923), 1931 + 452 * y)]
    elif ob.name.startswith("CTR • "):
        u = 24 + 512 * (x - 2.1)
        v = 24 + 464 * (0.224 - z)
        options = [(24 + 515 * (0.228 - z), 1931 + y * 458),
                   (u, v), (u, 1631 + 458 * y), (u, 724 + v)]
        if ob.name == "CTR • continuous cheek":
            # Carry one strip over the crown. The offset separates it from the underside chart.
            options.append((u - 10, 1631 + 92 * np.arctan2(y, z - 0.035)))
    elif ob.name.startswith("Floorplate"):
        options = [(1928 + 690 * y, 1390 + 650 * (-1.725 - z)),
                   (1624 + 600 * (x + 0.5), 1686 + 544 * (-1.735 - z)),
                   (1928 + 682 * y, 848 + 682 * (x + 0.505))]
    else:
        u = 1064 + 584 * (x + 0.475)
        v = 24 + 584 * (-0.620 - z)
        options = [(1704 + 590 * y, 848 + 590 * (-0.62 - z)),
                   (u, v), (1628 + 480 * (x + 0.48), 1944 + 540 * y), (504 + u, v)]
    return np.stack([np.column_stack(pair) for pair in options], axis=1) / SIZE


def project(ob, points, normals):
    coords = charts(ob, points)
    index = np.abs(normals).argmax(axis=1)
    if coords.shape[1] >= 4:
        # A few tiny faces on the upper edge have flipped normals before welding.
        # All of the magazine's lateral surfaces stay on their own side of the center plane.
        side = points[:, 1] if ob.name == SHELL else normals[:, 1]
        index[(index == 1) & (side < 0)] = 3
    if ob.name == "CTR • continuous cheek":
        faces = ob.data.polygons
        centers = np.array([ob.matrix_world @ f.center for f in faces])
        center = np.repeat(centers, [f.loop_total for f in faces], axis=0)
        outer = (center[:, 1] * normals[:, 1] + (center[:, 2] - 0.035) * normals[:, 2]) > 0.12
        index[outer & (center[:, 2] > 0.030) & (np.abs(normals[:, 0]) < 0.58)] = 4
    uv = coords[np.arange(len(points)), index].astype("<f4")
    assert 0 < uv.min() and uv.max() < 1, ob.name
    return uv


def export_uv(ob, points, interpolated):
    """Reproject the evaluated vertices to avoid carrying random bevel round-off into glTF."""
    options = charts(ob, points)
    delta = np.linalg.norm(options - interpolated[:, None, :], axis=2)
    assert np.all((delta * SIZE < 4).sum(axis=1) == 1), ob.name
    return options[np.arange(len(points)), delta.argmin(axis=1)]


def relief(objects, dg, kind, chart, x0, y0, width, height):
    """Sample the artwork in its atlas chart. Depth is measured in texels, with no studio lighting."""
    vertices, triangles = [], []
    for ob in objects:
        rubber = ob.name in {PAD, INSET}
        if kind == "heel":
            include = rubber
        elif kind == "stock":
            include = ob.name.startswith("CTR • ") and not rubber
        else:
            include = ob.name == SHELL
        if not include:
            continue
        ev = ob.evaluated_get(dg)
        mesh = ev.data
        pos = np.array([ev.matrix_world @ v.co for v in mesh.vertices])
        u, v = (charts(ob, pos)[:, chart] * SIZE).T
        if kind == "heel":
            depth = (pos[:, 0] - 3.74 - 0.10 * pos[:, 2]) * 790
        else:
            depth = pos[:, 1] * (512 if kind == "stock" else 584) * (1 if chart == 1 else -1)
        base = len(vertices)
        vertices.extend(np.column_stack((u - x0, v - y0, depth)).tolist())
        triangles.extend(tuple(base + i for i in tri.vertices) for tri in mesh.loop_triangles)
    cast = BVHTree.FromPolygons(vertices, triangles, all_triangles=True).ray_cast
    distances = np.fromiter((cast((u + 0.5, v + 0.5, 300), (0, 0, -1), 300)[3] or 300
                             for v in range(height) for u in range(width)), np.float32, count=height * width)
    return 300 - distances.reshape(height, width)


def ridges(depth):
    """Return signed curvature at two radii and a narrow, light-independent normal roll."""
    def contrast(radius):
        value = np.zeros_like(depth)
        for dx, dy in ((0, 1), (1, 0), (1, -1), (1, 1)):
            for step in (radius, -radius):
                delta = depth - np.roll(depth, (step * dx, step * dy), (0, 1))
                value += np.clip(delta / radius, -1, 1)
        return soften(value * 0.25)

    near, far = contrast(2), contrast(7)
    high = np.maximum(near, 0) + 0.45 * np.maximum(far, 0)
    low = np.maximum(-near, 0) + 0.48 * np.maximum(-far, 0)
    dy, dx = np.gradient(soften(depth, 3))
    slope = np.hypot(dx, dy)
    step = np.maximum.reduce([np.abs(depth - np.roll(depth, k, axis))
                              for k in (-4, 4) for axis in (0, 1)])
    weight = np.clip((slope - 0.68) / np.maximum(1.9, step * 0.30), 0, 1) / np.maximum(slope, 1)
    return high, low, dx * weight, dy * weight


def layers(rgb, shade, rough, metal, height, roll_x=0, roll_y=0):
    color = np.array(rgb, np.float32) + shade[..., None]
    finish = np.stack((np.full_like(rough, 255), rough, np.broadcast_to(metal, rough.shape)), axis=-1)
    dy, dx = np.gradient(height)
    normals = np.stack((-dx - roll_x, dy + roll_y, np.ones_like(dx)), axis=-1)
    normals /= np.linalg.norm(normals, axis=-1, keepdims=True)
    # Quantize the signed pair symmetrically, then reconstruct Z on the unit sphere.
    xy = np.rint((normals[..., :2] + 1) * 42.5) * 3
    z = np.sqrt(127.5 ** 2 - np.sum((xy - 127.5) ** 2, axis=-1)) + 127.5
    return color, finish, np.dstack((xy, z))


def molded(shape, seed, part, depth=None):
    """Fine molded grain on the cheek, coarser on the web, broken pebbles on the soft heel."""
    rng = np.random.default_rng(seed)
    y, x = np.indices(shape, np.float32) + 0.5
    grain = rng.standard_normal(shape).astype(np.float32)
    fleck = noise(rng, shape, 1.9, 1.9)
    stipple = noise(rng, shape, 3.1, 3.1)
    cloud = noise(rng, shape, 13, 14)
    wash = noise(rng, shape, 62, 45)
    high, low, dx, dy = ridges(depth) if depth is not None else (0, 0, 0, 0)
    polish = high * np.clip(0.87 + 0.20 * cloud + 0.16 * fleck, 0.12, 1.4)
    if part == "heel":
        pock = np.minimum(0, 0.52 + stipple + 0.38 * fleck)
        rubber = 0.53 * grain + 0.62 * fleck + 0.67 * pock
        shade = 2.8 * rubber + 0.66 * wash + 0.52 * cloud + 8 * polish - 5 * low
        rough = 188 + 8.3 * rubber + 6 * wash + 5 * cloud - 25 * polish + 7 * low
        height = (0.094 * rubber + 0.042 * stipple + 0.035 * cloud) * (1 - 0.31 * high)
        # Reserve headroom in the map for the rougher insert. glTF factors must remain <= 1.
        return layers((28, 31, 34), shade, 1.10 * rough, 0, height, 0.43 * dx, 0.43 * dy)

    grain_size = np.clip((y - 144) / 64, 0, 1) if part == "side" else float(part == "ends")
    peel = 0.57 * grain + 0.83 * fleck + (0.23 + grain_size * 0.28) * stipple
    scuff = hairlines(rng, shape) * np.clip(0.52 + 0.52 * wash + 0.7 * high, 0, 1.6)
    shade = (2.1 + 0.45 * grain_size) * peel + 0.48 * cloud + 0.66 * wash
    shade += 10 * polish - 6 * low + 7 * scuff
    rough = 143 + 6.8 * peel + 3.7 * wash + 2 * cloud - 24 * polish + 9 * low - 17 * scuff
    height = (0.071 + 0.024 * grain_size) * peel * (1 - 0.32 * high) + 0.022 * cloud - 0.065 * scuff
    if part == "crown":
        # A quiet lengthwise mold line, interrupted by the falloff at either end.
        seam = np.exp(-((y - 183 + 0.13 * cloud) / 0.95) ** 2) * np.clip((x - 36) / 42, 0, 1)
        height += 0.13 * seam
        rough -= 11 * seam
        shade += 4 * seam
    return layers((38, 41, 44), shade, 1.10 * rough, 0, height, 0.46 * dx, 0.46 * dy)


def draw_marks(rng, shape, curved):
    """Carry fine brush marks and occasional short scuffs along the existing sweep of the side panels."""
    height, width = shape
    row = np.arange(height, dtype=np.float32)[:, None]
    slide = row * (0.042 + 0.000137 * row) if curved else row * 0
    start = np.floor(slide).astype(int)
    indices = np.arange(width)[None, :] + start
    def bend(a):
        left = np.take_along_axis(a, indices % width, 1)
        right = np.take_along_axis(a, (indices + 1) % width, 1)
        return left + (right - left) * (slide - start).astype(np.float32)
    brush = bend(noise(rng, shape, 1.45, 56)) + 0.55 * bend(noise(rng, shape, 4.6, 128))
    return brush, bend(hairlines(rng, shape[::-1]).T)


def pressed(shape, seed, part, depth=None):
    rng = np.random.default_rng(seed)
    y, x = np.indices(shape, np.float32) + 0.5
    grain = rng.standard_normal(shape).astype(np.float32)
    peen = noise(rng, shape, 1.6, 1.8)
    cloud = noise(rng, shape, 13, 17)
    wash = noise(rng, shape, 47, 77)
    brush, scratch = draw_marks(rng, shape, part == "side")
    fine = 0.65 * grain + 0.66 * peen
    high, low, dx, dy = ridges(depth) if depth is not None else (0, 0, 0, 0)
    floor = part in {"sole", "lip", "end"}
    height = 0.031 * fine + 0.025 * brush + 0.023 * cloud
    if part == "side":
        # Keep the rubbed streaks on the outer lands. Fade them down inside the grooves.
        contact = np.clip((depth - 64) / 9, 0, 1)
        brush *= 0.54 + 0.46 * contact
        scratch *= 0.24 + 0.76 * contact
        low += 0.46 * (1 - contact)
    elif part == "sole":
        # The flat underside has a softly pressed perimeter. It is entirely a finish detail.
        across, along = np.abs(x - 120) - 69, np.abs(y - 249.7) - 190
        edge = np.hypot(np.maximum(across, 0), np.maximum(along, 0))
        dist = edge + np.minimum(np.maximum(across, along), 0) - 11
        high = np.exp(-((dist - 2.4) / 1.8) ** 2)
        low = np.exp(-((dist + 1.6) / 2.8) ** 2)
        height += 0.28 * high - 0.65 * low - 0.68 * np.clip(0.5 - dist / 8, 0, 1)
    elif part == "lip":
        diagonal = y - 18 - (0.136 * 544 + (x - 195) * 0.304 * 544 / 600)
        high = (0.51 * np.exp(-((diagonal - 10) / 2.4) ** 2)
                + 0.70 * np.exp(-((diagonal + 19) / 1.65) ** 2))
        brush = noise(rng, shape, 40, 3) * 0.45

    polish = high * np.clip(0.83 + 0.36 * cloud + 0.25 * peen + 0.12 * wash, 0.06, 1.7)
    scuff = scratch * np.clip(0.69 + 0.46 * wash + 0.56 * high, 0.12, 1.8)
    shade = 2 * fine + 1.26 * brush + 1.57 * wash + 0.85 * cloud + 22 * polish - 10 * low + 24 * scuff
    rough = (129 if floor else 120) + 5 * fine + 4.8 * brush + 6.5 * wash + 4 * cloud
    rough += 10 * low - 29 * polish - 34 * scuff
    metal = (135 if floor else 166) + 44 * polish - 17 * low + 16 * scuff
    height -= 0.13 * scuff
    return layers((42, 46, 50) if floor else (73, 78, 83), shade, rough, metal, height, 0.34 * dx, 0.34 * dy)


def make_maps(folder, objects, dg):
    maps = [np.full((SIZE, SIZE, 3), rgb, np.uint8)
            for rgb in ((37, 40, 43), (255, 145, 0), (128, 128, 255))]

    def tile(fn, seed, part, x, y, w, h, sample=None):
        depth = relief(objects, dg, *sample, x, y, w, h) if sample else None
        if depth is not None:
            # Leave voids flat for compression. Carry a 24-texel margin past each contour for mips.
            coverage = depth > 0
            for axis in (0, 1):
                for step in (1, 2, 4, 8, 9):
                    coverage = coverage | np.roll(coverage, step, axis) | np.roll(coverage, -step, axis)
        for pixels, value in zip(maps, fn((h, w), seed, part, depth), strict=True):
            tile_pixels = pixels[y:y+h, x:x+w]
            rgb = np.clip(np.rint(value), 0, 255).astype(np.uint8)
            if depth is None:
                tile_pixels[:] = rgb
            else:
                np.copyto(tile_pixels, rgb, where=coverage[..., None])

    for side, chart in enumerate((1, 3)):
        tile(molded, 1701 + side, "side", 0, 724 * side, 1040, 724, ("stock", chart))
        tile(pressed, 1703 + side, "side", 1040 + 504 * side, 0, 504, 824, ("mag", chart))
    tile(molded, 1705, "crown", 0, 1448, 1040, 366)
    tile(molded, 1706, "ends", 0, 1814, 800, 234)
    tile(molded, 1707, "heel", 800, 1814, 240, 234)
    tile(molded, 1708, "heel", 1040, 824, 368, 1224, ("heel", 0))
    tile(molded, 1709, "heel", 1408, 824, 192, 1224)
    tile(pressed, 1710, "spine", 1600, 824, 208, 844)
    tile(pressed, 1711, "sole", 1808, 824, 240, 536)
    tile(pressed, 1712, "end", 1808, 1360, 240, 308)
    tile(pressed, 1713, "lip", 1600, 1668, 448, 172)
    tile(pressed, 1714, "top", 1600, 1840, 448, 208)
    for name, pixels in zip(MAPS, maps):
        if name != MAPS[2]:
            pixels = pixels.reshape(SIZE // 2, 2, SIZE // 2, 2, 3).mean(axis=(1, 3))
        write_png(folder / (name + ".png"), pixels)
