"""V20 surface atlas for the two small moving modules, in Blender scene coordinates and texels."""
import numpy as np

from artwork import write_png
from finish16 import hairlines, noise
from finish17 import layers, ridges
from finish18 import depth_map, projection
from finish19 import rim_distance, ring

TRIGGER = "19_Trigger"
HANDLE = "11_Charging handle"
BLADE = "Trigger • curved blade"
WING = "Handle • swept wing"
MAPS = ("SlateColor", "SlateFinish", "SlateNormal")
SIZE = 1024

# Target names, projection axis, direction, centre, scale and atlas rectangle.
PANELS = (
    ((BLADE,), 1, 1, (0.6302, -0.6363), 1180, (0, 0, 216, 352)),
    ((BLADE,), 1, -1, (0.6302, -0.6363), 1180, (216, 0, 216, 352)),
    ((WING,), 2, 1, (1.2981, 0.2072), 1110, (432, 0, 296, 304)),
    ((WING,), 2, 1, (1.2981, -0.2072), 1110, (728, 0, 296, 304)),
    (("Handle • shoulder",), 2, 1, (1.3596, 0), 998, (0, 352, 316, 376)),
    (("Handle • bridge",), 2, 1, (1.376, 0), 978, (316, 352, 212, 212)),
    (("Handle • center channel",), 2, 1, (1.368, 0), 1180, (316, 564, 212, 164)),
)


def piece(ob):
    return ob.name.split(" • ")[-1].split(".")[0]


def outline(ob):
    """Walk the outline of the original flat face from the concealed top edge."""
    mesh = ob.data
    p = np.array([ob.matrix_world @ v.co for v in mesh.vertices])
    adj = {}
    for edge in mesh.edges:
        i, j = edge.vertices
        if edge.use_edge_sharp and p[i, 1] > 0 and p[j, 1] > 0:
            adj.setdefault(i, []).append(j)
            adj.setdefault(j, []).append(i)
    assert all(len(n) == 2 for n in adj.values())
    first = min(adj, key=lambda i: (-p[i, 2], p[i, 0]))
    path = [first, min(adj[first], key=lambda i: p[i, 0])]
    while path[-1] != first:
        i, j = adj[path[-1]]
        path.append(i if j == path[-2] else j)
        assert len(path) <= len(adj) + 1
    assert len(path) == len(adj) + 1
    return p[path][:, [0, 2]]


def wrap(ob, points):
    """Use distance around the curve, keeping the inner face and rounded end on one strip."""
    path = outline(ob)
    edges = np.diff(path, axis=0)
    lengths = np.linalg.norm(edges, axis=1)
    delta = points[:, None, [0, 2]] - path[None, :-1]
    u = np.clip((delta * edges).sum(axis=2) / lengths**2, 0, 1)
    nearest = np.linalg.norm(delta - u[:, :, None] * edges, axis=2).argmin(axis=1)
    along = np.r_[0, lengths.cumsum()][nearest] + lengths[nearest] * u[np.arange(len(u)), nearest]
    return 32 + along * (960 / lengths.sum())


def panel_index(ob):
    if piece(ob) == "swept wing":
        return 2 if ob.matrix_world.translation.y > 0 else 3
    return next((i for i, panel in enumerate(PANELS[4:], 4) if ob.name in panel[0]), None)


def charts(ob, points):
    x, y, z = points.T
    k = piece(ob)
    if ob.name == BLADE:
        options = [projection(p, x, y, z) for p in PANELS[:2]]
        u, v = wrap(ob, points), 956 - 1550 * y
        options.extend([(u, v), (u + 960, v), (u - 960, v)])
    elif k == "spine":
        u = 512 + 1060 * (x - 1.09)
        options = [(512 + 1060 * y, 808 - 900 * (z - 0.2392)),
                   (u, 808 - 900 * (z - 0.2392)), (u, 808 - 1010 * y)]
    else:
        a, b, c = ob.matrix_world.translation
        # The neutral field covers less prominent sides and the undersides of both wings.
        options = [(606 + 388 * (y - b), 608 - 1420 * (z - c)),
                   (792 + 700 * (x - a), 548 - 1080 * (z - c)),
                   (851 + 950 * (x - a), 668 - 292 * (y - b))]
        index = panel_index(ob)
        if index is not None:
            options.append(projection(PANELS[index], x, y, z))
        elif k == "flutes":
            options.append(((652 if b > 0 else 900) + (np.abs(y) - 0.2482) * 1500, 420 - 1500 * (z - 0.249)))
        elif k == "Socket head":
            options.append((964 + (x - a) * 2350, 552 - (y - b) * 2350))
    return np.stack([np.column_stack(pair) for pair in options], axis=1) / SIZE


def project(ob, points, normals):
    options = charts(ob, points)
    if ob.name == BLADE:
        index = np.where(normals[:, 1] > 0.5, 0, np.where(normals[:, 1] < -0.5, 1, 2))
        # Each polygon touching the seam must choose the same end of the strip.
        for poly in ob.data.polygons:
            loops = np.array(poly.loop_indices)
            if index[loops[0]] == 2 and np.ptp(options[loops, 2, 0]) > 0.5:
                index[loops[options[loops, 2, 0] < 0.5]] = 3
    else:
        index = np.abs(normals).argmax(axis=1)
        if options.shape[1] > 3:
            axis = 0 if piece(ob) == "flutes" else 2
            index[(index == axis) & (normals[:, axis] > 0.63)] = 3
    uv = options[np.arange(len(points)), index].astype("<f4")
    assert 0 < uv.min() and uv.max() < 1, ob.name
    return uv


def export_uv(ob, points, interpolated):
    options = charts(ob, points)
    index = np.linalg.norm(options - interpolated[:, None, :], axis=2).argmin(axis=1)
    uv = options[np.arange(len(index)), index]
    if ob.name == BLADE:
        # The bevel modifier interpolates arc length through the rounded transitions.
        # Stabilise last-bit differences between evaluations at 1/256 of a normal-map texel.
        scale = 256 * SIZE
        uv[index >= 2] = np.rint(interpolated[index >= 2] * scale) / scale
    return uv


def finish(shape, seed, kind, depth=None):
    """Separate broad matte faces, faint brush marks and narrow polished returns."""
    rng = np.random.default_rng(seed)
    y, x = np.indices(shape, dtype=np.float32) + 0.5
    x -= shape[1] / 2
    y -= shape[0] / 2
    grain = rng.standard_normal(shape, dtype=np.float32)
    peen = noise(rng, shape, 1.9, 2.05)
    haze = noise(rng, shape, 18, 19)
    brush = noise(rng, shape, 1.12, 23) if kind in {"flutes", "blade"} else noise(rng, shape, 21, 1.17)
    fine = 0.46 * grain + 0.72 * peen
    high, low, dx, dy = ridges(depth) if depth is not None else (0, 0, 0, 0)
    rub = np.clip(0.73 + 0.31 * haze + 0.16 * peen, 0.08, 1.32)
    polished = high * rub
    scuff = hairlines(rng, shape) * np.clip(0.53 + 0.29 * haze + 0.54 * high, 0, 1.1)
    shade = 1.92 * fine + 0.92 * haze + 11.6 * polished - 5.3 * low + 7.4 * scuff
    rough = 142 + 5.6 * fine + 4.8 * haze - 27 * polished + 6.4 * low - 19 * scuff
    metal = 146 + 39 * polished + 17 * scuff
    relief = 0.052 * fine * (1 - 0.36 * high) + 0.012 * brush - 0.06 * scuff
    rgb = (41, 44, 48)
    if kind == "blade":
        # A hairline along each flat, just inside the turn into the bevel.
        d = rim_distance(depth, 24)
        shoulder = np.exp(-((d - 6) / 4.25)**2)
        track = np.exp(-((d - 12.6) / 1.31)**2)
        shade += 9.2 * shoulder * rub + 1.16 * brush - 4.9 * track
        rough -= 9 + 17 * shoulder + 4 * brush - 9 * track
        metal += 27 + 28 * shoulder
        relief = 0.67 * relief - 0.124 * track
        rgb = (49, 52, 57)
    elif kind == "wing":
        # Follow the outline around the relief opening, keeping the floor darker than the face.
        surface = np.clip((depth - depth.max() + 6) / 4, 0, 1)
        edge = rim_distance(surface, 19)
        lip = np.exp(-((edge - 4.5) / 2.8)**2)
        border = np.exp(-((edge - 9.6) / 1.16)**2) * surface
        # The two outer shoulders catch broad, irregular patches of wear.
        corner = np.exp(-((np.abs(y) - 106) / 53)**2) * np.clip(rub + 0.21 * brush, 0, 1.35)
        glint = np.exp(-((edge - 3.1) / 1.72)**2) * corner
        shade += 6.1 * lip * rub - 6.4 * border - 10 * (1 - surface) + 9.5 * glint + 0.54 * brush
        rough += 2 - 17 * lip + 10.4 * border + 13 * (1 - surface) - 16 * glint - 2.1 * brush
        metal += 17 + 21 * glint
        relief += 0.035 * lip - 0.185 * border + 0.009 * brush
        rgb = (45, 48, 52)
    elif kind == "bridge":
        rgb = (51, 54, 58)
        line = ring(x, y, 144, 172, 20, 1.2)
        shade += 1.34 * brush - 5.2 * line
        rough += 5 * brush - 15 + 9 * line
        relief -= 0.118 * line
        relief += 0.025 * brush
        metal += 26
    elif kind == "channel":
        outline = ring(x, y, 106, 124, 17, 1.35)
        shade += 0.65 * brush - 6 * outline
        rough += 9 + 7 * outline
        relief -= 0.19 * outline
        rgb = (34, 37, 40)
    elif kind == "flutes":
        # Independent bands of satin at the ends of the nine raised marks on each side.
        centre = np.exp(-(y / 39)**4)
        ends = np.exp(-((np.abs(y) - 49) / 4.6)**2)
        edges = np.abs((x + 11.4) % 22.8 - 11.4)
        ridge = np.exp(-((edges - 4.1) / 1.75)**2)
        shade += 1.42 * brush + 5.6 * centre + (9 * ridge + 11 * ends) * rub
        rough -= 8 + 9 * centre + (14 * ridge + 21 * ends) * rub + 5 * brush
        relief = 0.48 * relief + 0.032 * brush + 0.049 * ridge
        metal += 46
        rgb = (46, 48, 51)
    elif kind == "round":
        r = np.hypot(x, y)
        rim = np.exp(-((r - 38) / 1.9)**2)
        turning = np.sin(r * 1.97 + 0.32 * peen)
        shade += 7.2 * rim + 1.5 * turning
        rough -= 16 + 18 * rim + 5 * turning
        metal += 49
        relief = 0.46 * relief - 0.108 * rim + 0.033 * turning
        rgb = (49, 50, 52)
    elif kind == "spine":
        edge = np.exp(-((np.abs(y) - 56) / 5.5)**2)
        shade += 1.3 * brush + 5.8 * edge * rub
        rough -= 5 * brush + 17 * edge * rub
        relief += 0.021 * brush
        rgb = (42, 44, 47)
    elif kind == "sides":
        rough += 6
        shade += 0.4 * brush
    return layers(rgb, shade, rough, metal, relief, 0.24 * dx, 0.24 * dy)


def curved_strip():
    """The long grain bends with the geometry. Leave matching texels on either side of the join."""
    shape = (136, 960)
    rng = np.random.default_rng(2021)
    y, x = np.indices(shape, dtype=np.float32) + 0.5
    y -= shape[0] / 2
    grain = rng.standard_normal(shape, dtype=np.float32)
    brush = noise(rng, shape, 30, 1.23)
    rub = noise(rng, shape, 36, 12)
    fleck = noise(rng, shape, 2.1, 2.3)
    blend = np.clip(np.minimum(x, 960 - x) / 46, 0, 1)
    for field in (brush, rub, fleck):
        field *= blend
        field += (1 - blend) * np.roll(field, 480, axis=1)
    edge = np.exp(-((np.abs(y) - 44) / 5.5)**2)
    wear = np.exp(-((x - 268) / 138)**4 - (y / 37)**4)
    lines = np.exp(-((np.abs(y) - 32.5) / 1.34)**2) * np.exp(-((x - 235) / 174)**6)
    shade = 0.98 * grain + 1.15 * brush + 1.42 * fleck + 0.9 * rub + 8.4 * wear + 6 * edge - 8 * lines
    rough = 127 + 3 * grain + 6 * brush + 4 * rub + 4 * fleck - 24 * wear - 14 * edge + 18 * lines
    height = (0.022 * grain + 0.025 * fleck + 0.031 * brush) * (1 - 0.38 * wear) - 0.20 * lines
    columns = (np.arange(SIZE) - 32) % 960
    return layers((47, 50, 54), shade[:, columns], rough[:, columns],
                  (188 + 29 * wear + 19 * edge)[:, columns], height[:, columns])


def make_maps(folder, objects, dg):
    maps = [np.full((SIZE, SIZE, 3), rgb, np.uint8)
            for rgb in ((41, 44, 48), (255, 145, 146), (128, 128, 255))]

    def tile(x, y, values):
        for pixels, value in zip(maps, values, strict=True):
            h, w = value.shape[:2]
            pixels[y:y+h, x:x+w] = np.clip(np.rint(value), 0, 255).astype(np.uint8)

    parts = ("blade", "blade", "wing", "wing", "shoulder", "bridge", "channel")
    for i, panel in enumerate(PANELS):
        x, y, w, h = panel[-1]
        depth = depth_map(objects, dg, panel)
        tile(x, y, finish((h, w), 2000 + i, parts[i], depth))
    for i in range(2):
        tile(528 + i * 248, 352, finish((136, 248), 2010 + i, "flutes"))
    tile(528, 488, finish((240, 496), 2012, "sides"))
    tile(904, 492, finish((120, 120), 2013, "round"))
    tile(0, 728, finish((160, SIZE), 2014, "spine"))
    tile(0, 888, curved_strip())
    for name, pixels in zip(MAPS, maps, strict=True):
        if name != MAPS[2]:
            pixels = pixels.reshape(SIZE // 2, 2, SIZE // 2, 2, 3).mean(axis=(1, 3))
        write_png(folder / (name + ".png"), pixels)
