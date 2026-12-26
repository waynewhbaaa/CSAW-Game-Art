"""Generate original PBR maps for the visible black panels, using the V15 artwork as a relief guide."""
import numpy as np
from mathutils.bvhtree import BVHTree

from artwork import write_png

MAPS = ("CarbonColor", "CarbonFinish", "CarbonNormal")
SIZE = 2048
SCALE = 592
SHROUD = "Shroud • vented"
GUARD = "06_Handguard"


def rail(name):
    return name.startswith(("Rail ", "Upper • spine"))


def side_chart(guard, left, x, z):
    """Return texel coordinates. The two sides have independent wear patterns."""
    if guard:
        along, across = 16 + SCALE * (x + 2.64), SCALE * (0.289 - z)
        return (1512 + across, along) if left else (along, 1468 + across)
    return 16 + SCALE * (x + 0.86), (742 if left else 16) + SCALE * (0.289 - z)


def charts(ob, points):
    """Project onto ends, flats and the two sides. V runs down the PNG, as in glTF."""
    x, y, z = points.T
    # Slender end faces and horizontal flats share the quieter part of the sheet.
    offset = 0.30 if ob.name.startswith(("06A • 08", "06A • 16")) else 0
    options = [(1400 + 481 * (z + 0.90), 1474 + 503 * (y + 0.232)),
               (16 + 465 * (x + 2.64), 1978 + 245 * (y - offset))]
    if rail(ob.name):
        options.append((16 + 500 * (x + 2.55), 1826 + 425 * (0.351 - z)))
    else:
        options.extend(side_chart(ob.parent.name == GUARD, back, x, z) for back in (False, True))
    return np.stack([np.column_stack(pair) for pair in options], axis=1) / SIZE


def project(ob, points, normals):
    """Assign one chart per original face."""
    nx, ny, nz = np.abs(normals).T
    side = (ny >= nx) & (ny >= nz)
    if ob.name == SHROUD:
        # Keep the upper and lower slopes on the same chart as the cutout lips.
        outside = np.sign(points[:, 1]) == np.sign(normals[:, 1])
        side |= (ny > 0.46) & (ny > nx) & outside
    lateral = 2 if rail(ob.name) else 2 + (normals[:, 1] < 0)
    index = np.where(side, lateral, np.where(nx > nz, 0, 1))
    uv = charts(ob, points)[np.arange(len(points)), index].astype("<f4")
    assert 0 < uv.min() and uv.max() < 1, (ob.name, uv.min(axis=0), uv.max(axis=0))
    return uv


def export_uv(ob, points, interpolated):
    """Use Blender's chart selection without inheriting round-off in generated bevel UVs."""
    options = charts(ob, points)
    delta = np.linalg.norm(options - interpolated[:, None, :], axis=2)
    # Every evaluated corner must identify exactly one chart, even along a bevel.
    assert np.all((delta * SIZE < 4).sum(axis=1) == 1), ob.name
    return options[np.arange(len(points)), delta.argmin(axis=1)]


def shell_depth(objects, depsgraph, guard):
    """Sample the visible half of the mesh. Exclude raised type and moving or removable parts."""
    vertices, triangles = [], []
    for ob in objects:
        if (ob.parent.name == GUARD) != guard or rail(ob.name) or ob.name.startswith(("06A", "06D")):
            continue
        mesh = ob.evaluated_get(depsgraph).data
        base = len(vertices)
        vertices.extend(ob.matrix_world @ v.co for v in mesh.vertices)
        triangles.extend(tuple(base + i for i in tri.vertices) for tri in mesh.loop_triangles)
    tree = BVHTree.FromPolygons(vertices, triangles, all_triangles=True)
    width, height = (1344, 368) if guard else (1496, 726)
    xs = [(i + 0.5 - 16) / SCALE - (2.64 if guard else 0.86) for i in range(width)]
    zs = [0.289 - (i + 0.5 - 16) / SCALE for i in range(height)]
    for sign in (1, -1):
        origin = 0.5 * sign
        direction = (0, -sign, 0)
        cast = tree.ray_cast
        depths = np.fromiter((cast((x, origin, z), direction, 0.5)[3] or 0.5
                              for z in zs for x in xs), dtype=np.float32, count=height * width)
        yield 0.5 - depths.reshape(height, width)


def soften(a, passes=1):
    for _ in range(passes):
        for axis in (0, 1):
            a = (2 * a + np.roll(a, 1, axis) + np.roll(a, -1, axis)) * 0.25
    return a


def curvature(depth, step):
    # Opposite samples cancel on flat slopes. Limit each difference to avoid
    # imprinting the depth of the whole object along an opening.
    total = np.zeros_like(depth)
    for dx, dy in [(0, step), (step, 0), (step, step), (step, -step)]:
        for s in (-1, 1):
            delta = depth - np.roll(depth, (s * dx, s * dy), (0, 1))
            total += np.clip(delta * (SCALE / step), -1, 1)
    return soften(total * 0.25)


def noise(rng, shape, sx, sy):
    y, x = np.indices(shape, dtype=np.float32)
    x /= sx
    y /= sy
    i, j = x.astype(int), y.astype(int)
    s, t = x - i, y - j
    s, t = s * s * (3 - 2 * s), t * t * (3 - 2 * t)
    lattice = rng.standard_normal((j.max() + 2, i.max() + 2)).astype(np.float32)
    return ((1 - t) * ((1 - s) * lattice[j, i] + s * lattice[j, i + 1])
            + t * ((1 - s) * lattice[j + 1, i] + s * lattice[j + 1, i + 1])).astype(np.float32)


def hairlines(rng, shape):
    """Sporadic, tapered rub marks. Most of the contrast belongs in the sheen."""
    result = np.zeros(shape, dtype=np.float32)
    for _ in range(result.size // 3900):
        x0, y0 = rng.uniform(0, shape[::-1])
        angle = rng.normal(0, 0.46) if rng.random() < 0.75 else rng.uniform(0, np.pi)
        length = rng.uniform(4, 43)
        dx, dy = np.cos(angle) * length, np.sin(angle) * length
        x, y = int(x0), int(y0)
        roi = np.s_[max(0, y - int(abs(dy)) - 3):y + int(abs(dy)) + 4,
                    max(0, x - int(abs(dx)) - 3):x + int(abs(dx)) + 4]
        v, u = np.indices(result[roi].shape) + np.array([roi[0].start, roi[1].start])[:, None, None]
        t = np.clip(((u - x0) * dx + (v - y0) * dy) / length ** 2, 0, 1)
        distance = np.hypot(u - x0 - t * dx, v - y0 - t * dy)
        result[roi] += rng.uniform(0.25, 1.0) * np.sin(t * np.pi) * np.exp(-(distance / 0.63) ** 2)
    return result


def coat(depth, seed, guard=False, rotated=False, strip=False):
    """Derive edge polish and a tangent-space roll from the actual silhouette, without baking lights."""
    rng = np.random.default_rng(seed)
    shape = depth.shape
    grain = rng.standard_normal(shape).astype(np.float32)
    peen = noise(rng, shape, 1.7, 1.7)
    cloud = noise(rng, shape, 17, 12)
    wash = noise(rng, shape, 85, 57)
    streak = noise(rng, shape, 42, 1.8)
    scratches = hairlines(rng, shape)
    near, far = curvature(depth, 2), curvature(depth, 7)
    edge = np.maximum(near, 0)
    rub = (0.71 * edge + 0.29 * np.maximum(far, 0)) * np.clip(0.78 + cloud * 0.35 + peen * 0.22, 0, 1.7)
    recess = np.maximum(-near, 0) + 0.45 * np.maximum(-far, 0)
    fine = 0.82 * grain + 0.55 * peen
    shade = 1.75 * fine + 0.82 * cloud + 1.15 * wash + 0.37 * streak
    shade += 15 * rub - 8 * recess + (11 + 10 * rub) * scratches
    color = np.array((53, 56, 61) if guard else (62, 65, 69), dtype=np.float32) + shade[..., None]
    rough = (122 if guard else 120) + 4.5 * fine + 4 * wash + 3 * cloud + 2 * streak
    rough += 10 * recess - 22 * rub - 30 * scratches
    metal = (168 if guard else 145) + 38 * rub - 15 * recess
    if not guard and not strip:
        # Slightly softer black below the division between the two receiver sections.
        amount = np.clip((np.arange(shape[0])[:, None] - 306) / 18, 0, 1)
        color -= amount[..., None] * [3, 4, 5]
        rough += 7 * amount
        metal -= 6 * amount

    height = 0.032 * fine + 0.019 * cloud + 0.012 * streak - 0.10 * scratches
    if strip:
        # The ends and horizontal strips have less texel density than the side panels.
        height *= 0.65
        rough = 121 + (rough - 121) * 0.66
    bevel_y, bevel_x = np.gradient(soften(depth, 2) * SCALE)
    magnitude = np.hypot(bevel_x, bevel_y)
    # Normalize by the local step so that a deep opening gets a thin glint
    # instead of a wide, uniformly polished ring.
    step = np.maximum.reduce([np.abs(depth - np.roll(depth, k, axis))
                              for axis in (0, 1) for k in (-4, 4)])
    strength = np.clip((magnitude - 1.0) / np.maximum(3.5, step * SCALE * 0.32), 0, 1)
    falloff = (0.38 if guard else 0.5) * strength / np.maximum(magnitude, 1)
    dy, dx = np.gradient(height)
    dx, dy = dx + bevel_x * falloff, dy + bevel_y * falloff
    if rotated:
        dx, dy = dy, dx
    normals = np.stack((-dx, dy, np.ones_like(dx)), axis=-1)
    normals /= np.linalg.norm(normals, axis=-1, keepdims=True)
    finish = np.stack((np.full_like(rough, 255), rough, metal), axis=-1)
    # Keep X and Y symmetric around zero. Recompute Z on the unit sphere.
    xy = np.rint((normals[..., :2] + 1) * 42.5) * 3
    z = np.sqrt(127.5 ** 2 - np.sum((xy - 127.5) ** 2, axis=-1)) + 127.5
    return color, finish, np.dstack((xy, z))


def make_maps(folder, objects, depsgraph):
    # Side charts use the most texels. Tuck the end faces and top strips in the margins.
    maps = [np.full((SIZE, SIZE, 3), rgb, dtype=np.uint8)
            for rgb in ((58, 61, 66), (255, 121, 156), (128, 128, 255))]

    def place(values, x, y, rotated=False):
        for target, data in zip(maps, values):
            if rotated:
                data = data.transpose(1, 0, 2)
            h, w = data.shape[:2]
            target[y:y+h, x:x+w] = np.rint(data).clip(0, 255).astype(np.uint8)

    for guard in (False, True):
        for back, depth in enumerate(shell_depth(objects, depsgraph, guard)):
            rotate = guard and back
            x, y = side_chart(guard, back, -2.64 if guard else -0.86, 0.289)
            place(coat(depth, 1602 + guard * 4 + back, guard, rotate), round(x) - 16, round(y) - 16, rotate)
    place(coat(np.zeros((368, 682), np.float32), 1610, strip=True), 1366, 1452)
    place(coat(np.zeros((228, SIZE), np.float32), 1611, guard=True, strip=True), 0, 1820)
    for name, pixels in zip(MAPS, maps):
        # Store narrow glints at 2K. Supersample the slower-changing color and finish at 2x.
        if name != MAPS[2]:
            pixels = pixels.reshape(SIZE // 2, 2, SIZE // 2, 2, 3).mean(axis=(1, 3))
        write_png(folder / (name + ".png"), pixels)
