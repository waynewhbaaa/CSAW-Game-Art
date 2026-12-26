"""Directional metal and graphite atlas for the V25 game artwork. Coordinates are in normal-map pixels."""
import numpy as np
from mathutils.bvhtree import BVHTree

from artwork import write_png
from finish16 import hairlines, noise, soften
from finish17 import layers
from finish19 import rim_distance

UPPER = "02_Upper receiver"
UV = "25 • Assist and deflector"
MAPS = ("AssistColor", "AssistFinish", "AssistNormal")
SIZE = (2048, 1024)
RADIAL = {"06A06", "06A07", "06A08", "06A09", "06A10", "06A13", "06A14", "06A15", "06A16", "06A17"}
CAP = (0, 0, 496, 496)
FIN = (496, 0, 440, 496)
CHEEK = (936, 0, 424, 496)
SLOPE = (1360, 0, 456, 496)
DOT = (1816, 0, 232, 232)
DARK = (1816, 232, 232, 264)
WRAP = (0, 496, 1128, 528)
PLATE = (1128, 496, 544, 318)
WALL = (1128, 814, 544, 210)
END = (1672, 496, 376, 376)
RETURN = (1672, 872, 376, 152)

# Common direction of the circular sections, fitted to the vertices of the original button.
AXIS = np.array((0.91940068, 0.3697467, -0.13412596))
AXIS /= np.linalg.norm(AXIS)
CENTER = np.array((1.19222736, 0.36171189, -0.01727985))
U = np.cross([0, 0, 1], AXIS)
U /= np.linalg.norm(U)
V = np.cross(AXIS, U)


def radial(pts):
    delta = pts - CENTER
    x, y = delta @ U, delta @ V
    return delta @ AXIS, x, y, np.arctan2(y, x), np.hypot(x, y)


def tag(ob):
    return ob.name[:3] + ob.name.split()[2]


def xy(tile, x, y):
    u, v, w, h = tile
    return np.column_stack((u + w * 0.5 + x, v + h * 0.5 - y))


# Project the crest, the sloping face and its underside independently.
FACING = np.array((-0.747, 0.665, 0.0))
FACING /= np.linalg.norm(FACING)
ACROSS = np.cross(FACING, [0, 0, 1.0])
UP = np.array((0.0, 0.0, 1.0))
FIN_CENTER = np.array((0.75, 0.26, 0.07)) - 0.034 * ACROSS - 0.049 * FACING
ANGLES = {
    FIN: (ACROSS, UP, FACING, 1560),
    CHEEK: (FACING, UP, ACROSS, 1510),
    SLOPE: (ACROSS, FACING, -UP, 1620),
}
PIPS = {"06A11", "06A12", "07F03", "07F04"}


def spot_basis(key):
    normal = np.array((-0.347906, 0.923567, 0.161199) if key.startswith("06A")
                      else (-0.008507, 0.653368, -0.756993))
    u = np.cross(normal, UP)
    u /= np.linalg.norm(u)
    return u, np.cross(normal, u), normal


def charts(ob, points):
    key = tag(ob)
    x, y, z = points.T
    if key in RADIAL:
        s, u, v, angle, _ = radial(points)
        options = [(WRAP, xy(WRAP, 542 + s * 2140, (angle + step) * (232 / np.pi)))
                   for step in (0, 2 * np.pi, -2 * np.pi)]
        options.extend([(CAP, xy(CAP, u * 3180, v * 3180)), (END, xy(END, u * 2000, v * 2000))])
    elif key == "07F01":
        q = points - FIN_CENTER
        options = [(rect, xy(rect, scale * (q @ u), scale * (q @ v)))
                   for rect, (u, v, _, scale) in ANGLES.items()]
        options.append((WALL, xy(WALL, (q @ ACROSS) * 1650, (q @ UP) * 640)))
    elif key in PIPS:
        u, v, normal = spot_basis(key)
        q = points - np.array(ob.matrix_world.translation)
        a, b, c = q @ u, q @ v, q @ normal
        options = [(DOT, xy(DOT, a * 8420, b * 8420)), (RETURN, xy(RETURN, a * 13200, c * 26400)),
                   (RETURN, xy(RETURN, b * 13200, c * 26400))]
    else:
        depth = y - ob.matrix_world.translation.y
        options = [(PLATE, xy(PLATE, (x - 0.844) * 1100, (z - 0.048) * 1100)),
                   (WALL, xy(WALL, (x - 0.844) * 1100, depth * 970)),
                   (RETURN, xy(RETURN, (z - 0.048) * 1290, depth * 750)),
                   (DARK, xy(DARK, (x - 0.844) * 442, (z - 0.048) * 885))]
    return [k for k, _ in options], np.stack([uv for _, uv in options], axis=1) / SIZE


def project(ob, points, normals):
    key = tag(ob)
    _, uv = charts(ob, points)
    if key in RADIAL:
        _, a, b, angle, _ = radial(points)
        starts = [p.loop_start for p in ob.data.polygons]
        center = np.arctan2(np.add.reduceat(b, starts), np.add.reduceat(a, starts))
        center = np.repeat(center, [p.loop_total for p in ob.data.polygons])
        which = np.where(angle - center > np.pi, 2, np.where(angle - center < -np.pi, 1, 0))
        axial = normals @ AXIS
        which[np.abs(axial) > 0.82] = 4
        if key == "06A13":
            which[axial > 0.19] = 3
        if key in {"06A14", "06A15", "06A16"}:
            which[np.abs(axial) > 0.05] = 3
        if key in {"06A07", "06A08", "06A09", "06A17"}:
            which[np.abs(axial) > 0.09] = 4
    elif key == "07F01":
        dots = normals @ np.stack([FACING, ACROSS, UP], axis=1)
        which = np.abs(dots).argmax(axis=1)
        which[dots[:, 0] > 0.55] = 0
        # Keep the marks on the outside of the sloping face.
        which[(which == 0) & (dots[:, 0] < 0)] = 3
    elif key in PIPS:
        u, v, normal = spot_basis(key)
        which = np.choose(np.abs(normals @ np.stack([u, v, normal], axis=1)).argmax(axis=1),
                          [2, 1, 0])
    else:
        which = np.choose(np.abs(normals).argmax(axis=1), [2, 0, 1])
        if key in {"06A01", "06A03", "07F02"}:
            which[which == 0] = 3
    result = uv[np.arange(len(points)), which].astype("<f4")
    assert result.min() > 0 and result.max() < 1, (ob.name, result.min(), result.max())
    return result


def export_uv(ob, points, interpolated):
    _, options = charts(ob, points)
    ids = np.linalg.norm(options - interpolated[:, None, :], axis=2).argmin(axis=1)
    return options[np.arange(len(points)), ids]


def relief_map(ob, dg, rect):
    """Orthographic depth in texels. Keep wear tied to the curved borders of the original artwork."""
    if rect == PLATE:
        u, v, normal, scale = (1, 0, 0), UP, (0, 1, 0), 1100
        center = (0.844, 0, 0.048)
    else:
        u, v, normal, scale = ANGLES[rect]
        center = FIN_CENTER
    ev = ob.evaluated_get(dg)
    q = np.array([ev.matrix_world @ p.co for p in ev.data.vertices]) - center
    w, h = rect[2:]
    d = scale * (q @ normal)
    proj = np.column_stack((w / 2 + scale * (q @ u), h / 2 - scale * (q @ v), d - d.min() + 28))
    triangles = [t.vertices[:] for t in ev.data.loop_triangles]
    cast = BVHTree.FromPolygons(proj, triangles, all_triangles=True).ray_cast
    samples = np.fromiter((cast((i + 0.5, j + 0.5, 980), (0, 0, -1), 980)[3] or 980
                           for j in range(h) for i in range(w)), np.float32, count=h * w)
    return 980 - samples.reshape(h, w)


def contact_marks(x, y, cloud, fleck):
    """Small broken streaks just on the visible bevel and broad facet."""
    result = np.zeros_like(x)
    for cx, cy, slope, length, width, weight in (
            (39, -67, 0.37, 39, 2.3, 0.91), (27, -60, 0.31, 22, 1.1, 0.85),
            (36, -70, 0.37, 18, 0.89, 0.77), (-29, -35, 0.54, 15, 1.4, 0.66),
            (12, -17, 0.62, 21, 1.31, 0.74), (21, -10, 0.6, 12, 0.93, 0.44),
            (-24, -88, 0.17, 11, 0.87, 0.58), (29, -55, 0.34, 6, 1.18, 0.92),
            (45, -79, 0.28, 17, 0.97, 0.79)):
        a = x - cx
        b = y - cy + slope * a + 0.43 * fleck + 1.8 * cloud
        result += weight * np.exp(-(a / length)**2 - (b / width)**2)
    return result * np.clip(0.88 + 0.65 * fleck + 0.27 * cloud, 0.04, 1.32)


def finish(rect, seed, depth=None):
    rng = np.random.default_rng(seed)
    w, h = rect[2:]
    shape = (h, w)
    y, x = np.indices(shape, np.float32) + 0.5
    x -= w / 2
    y -= h / 2
    grain = rng.standard_normal(shape, dtype=np.float32)
    fleck = noise(rng, shape, 2.5, 2.1)
    cloud = noise(rng, shape, 45, 29)
    brush = noise(rng, shape, 49, 1.3)
    rub = np.clip(0.69 + 0.26 * cloud + 0.15 * fleck, 0.06, 1.16)
    scuff = hairlines(rng, shape)
    tone = 1.9 * grain + 1.7 * fleck + 2.2 * cloud + 5.1 * scuff
    rough = 134 + 4.5 * grain + 4.8 * fleck + 6.4 * cloud - 18 * scuff
    metal = 166 + 21 * scuff
    relief = 0.031 * grain + 0.029 * fleck - 0.037 * scuff
    rgb = (51, 54, 58)
    if rect in (CAP, END, DOT):
        r = np.hypot(x, y)
        turn = (np.sin(1.23 * r + 0.21 * fleck) + 0.56 * np.cos(1.79 * r + cloud * 0.22)) * rub
        if rect == CAP:
            # Rub the three crowns independently of the dark grooves. Leave a fine witness near the lip.
            peaks = np.minimum(np.abs(r - 182.2), np.minimum(np.abs(r - 126), np.abs(r - 73.5)))
            rim = np.exp(-((r - 209) / 4.8)**2)
            witness = np.exp(-((r - 205.8) / 1.85)**2)
            wear = (np.exp(-(peaks / 10.5)**2) + 0.48 * rim) * rub
            low = np.exp(-(np.minimum(np.abs(r - 156), np.abs(r - 100)) / 9.5)**2)
            center = np.clip((44 - r) / 5.5, 0, 1)
            # Hairline arcs are intermittent to keep the edge from reading as painted stripes.
            arc = np.exp(-((peaks - 15.4) / 1.26)**2) * np.clip(1.4 * cloud + 0.21 * fleck, 0, 1)
            tone += 14 * arc + 3.1 * turn + 17 * wear - 11 * witness - 8 * low + 5.6 * scuff + 4 * center
            rough -= 19 * arc + 20 + 6 * turn + 21 * wear - 12 * witness - 14 * low - 9 * center
            metal += 35 + 18 * wear - 22 * low
            relief = 0.46 * relief + 0.046 * turn - 0.081 * arc - 0.124 * witness + 0.074 * wear
            rgb = (68, 72, 76)
        else:
            radius = 78 if rect == DOT else 146
            bright = np.exp(-((r - radius) / 6.4)**2) * rub
            dim = np.clip((0.86 * radius - r) / 7.2, 0, 1)
            tone += 2.8 * turn + 17 * bright - 10 * dim
            rough -= 21 + 6 * turn + 21 * bright - 23 * dim
            metal += 32 - 29 * dim + 14 * bright
            relief = 0.58 * relief + 0.047 * turn + 0.076 * bright
            rgb = (68, 71, 75)
    elif rect == WRAP:
        s = (x - 542) / 2.14
        ring = noise(rng, shape, 1.4, 56)
        turn = np.cos(1.64 * x + 0.23 * fleck) * rub
        back = np.clip((-s - 162) / 7.4, 0, 1)
        band = np.minimum(np.abs(s + 150), np.abs(s + 35))
        lip = np.minimum(np.abs(s + 168), np.minimum(np.abs(s + 20), np.abs(s + 5)))
        score = np.exp(-((s + 12.7) / 0.91)**2)
        fade = np.exp(-((s + 153.5) / 12.4)**2) + np.exp(-((s + 28) / 7)**2)
        gloss = rub * (np.exp(-(lip / 3.8)**2) + 0.53 * np.exp(-(band / 2.1)**2))
        satin = 1 - 0.66 * back
        marks = 1.55 * turn + 2.3 * ring + 1.65 * brush
        tone += marks * satin + 18 * gloss - 10 * score - 11 * fade - 10 * back + 4 * scuff
        rough -= 23 + 2 * marks * satin + 23 * gloss - 14 * fade - 12 * back - 9 * score
        metal += 30 + 17 * gloss - 19 * fade - 20 * back
        relief = (0.49 + 0.33 * back) * relief + (0.026 * turn + 0.022 * ring) * satin
        relief += 0.057 * gloss - 0.129 * score + 0.013 * brush
        # Continue through both angular cuts before differentiating the height map.
        fade = np.linspace(0, 1, h - 464, dtype=np.float32)[:, None]
        for values in (tone, rough, metal, relief):
            shared = values[464:] * (1 - fade) + values[:-464] * fade
            values[464:] = values[:-464] = shared
        rgb = (64, 68, 73)
    elif rect in ANGLES:
        # Vary sheen over the rounded crest, leaving the plane quiet. Avoid projecting wear through a seam.
        d = rim_distance(depth, 17)
        level = soften(depth, 4)
        dy, dx = np.gradient(level)
        slope = np.hypot(dx, dy)
        change = (level - soften(level, 37)) / np.hypot(slope, 1)
        ridge = np.clip((change - 0.046) * 2.64, 0, 1) * np.clip((d - 3.8) / 6.5, 0, 1)
        edge = np.exp(-((d - 4.5) / 2.6)**2)
        wear = rub * (0.75 * edge + 0.82 * ridge)
        brass = contact_marks(x, y, cloud, fleck) if rect == FIN else np.zeros_like(x)
        tone += 1.3 * brush + 20 * wear + 5.5 * scuff
        rough -= 9 + 3.8 * brush + 31 * wear + 29 * brass
        metal += 7 + 32 * wear + 29 * brass
        relief += 0.014 * brush + 0.061 * wear - 0.075 * brass
        rgb = np.array((54, 57, 61)) + brass[..., None] * (54, 36, 16)
    elif rect == PLATE:
        d = rim_distance(depth, 16)
        wear = np.exp(-((d - 2.9) / 2.4)**2) * rub
        shadow = np.exp(-((d - 7) / 3.9)**2)
        tone += 14 * wear - 3.2 * shadow + 1.66 * brush
        rough -= 22 * wear + 4.1 * brush
        metal += 22 * wear
        relief += 0.056 * wear + 0.014 * brush
        rgb = (53, 57, 61)
    elif rect == DARK:
        tone *= 0.71
        rough += 13
        metal -= 52
        relief *= 0.7
        rgb = (32, 34, 37)
    else:
        tone += 1.68 * brush
        rough -= 9 + 4.9 * brush
        metal += 7
        relief += 0.015 * brush
    return layers(rgb, tone, rough, metal, relief)


def make_maps(folder, objects, dg):
    maps = [np.full((SIZE[1], SIZE[0], 3), rgb, np.uint8)
            for rgb in ((45, 48, 51), (255, 137, 151), (128, 128, 255))]

    def tile(rect, seed, depth=None):
        x, y, w, h = rect
        values = finish(rect, seed, depth)
        for pixels, value in zip(maps, values, strict=True):
            pixels[y:y+h, x:x+w] = np.clip(np.rint(value), 0, 255).astype(np.uint8)

    for i, rect in enumerate((CAP, FIN, CHEEK, SLOPE, DOT, DARK, WRAP, PLATE, WALL, END, RETURN)):
        depth = None
        if rect in ANGLES or rect == PLATE:
            depth = relief_map(objects["06A02" if rect == PLATE else "07F01"], dg, rect)
        tile(rect, 2500 + i, depth)
    for name, pixels in zip(MAPS, maps, strict=True):
        if name != MAPS[2]:
            pixels = pixels.reshape(SIZE[1] // 2, 2, SIZE[0] // 2, 2, 3).mean(axis=(1, 3))
        write_png(folder / (name + ".png"), pixels)
