"""Surface atlas for the V24 port, inner panel and rolled trim. Coordinates are in normal-map pixels."""
import numpy as np

from artwork import write_png
from finish16 import hairlines, noise, soften
from finish17 import layers
from finish18 import depth_map
from finish19 import rim_distance

UPPER = "02_Upper receiver"
LID = "13_Dust cover"
PORT = "20_Port highlight"
UV = "24 • Port and inner cover"
MAPS = ("WindowColor", "WindowFinish", "WindowNormal")
SIZE = (2048, 1024)

# Tile, centre in the closed pose, density. Texture borders extend beyond each outline.
BAND = ((0, 0, 1500, 292), (0.2086, 0.05045), 1830)
ROUND = ((1500, 0, 224, 292), (0.4605, 0.0654), 4850)
CENTRE = ((1724, 0, 324, 292), (0.21, 0.061), 2360)
FRAME = ((0, 292, 1024, 300), (0.21, 0.05), 1210)
INSIDE = ((1024, 292, 1024, 300), (0.21, 0.0522), 1240)
ROLL = (0, 592, 1640, 264)
END = (1640, 592, 202, 264)
SPOT = (1842, 592, 206, 264)
BOTTOM = (0, 856, 1024, 168)
SIDE = (1024, 856, 512, 168)
DARK = (1536, 856, 512, 168)


def tag(ob):
    if ob.name == "Cover • hinge":
        return "shaft"
    return ob.name[:3] + ob.name.split()[2]


def rolled(key):
    return key.startswith("08H") or key in {"shaft", "08E12"}


def panel(key):
    if key == "08C01":
        return BAND
    if key.startswith("08C"):
        return ROUND
    if key in {"08E09", "08E10"}:
        return SPOT, (0.1986, 0.0663), 11300
    if key.startswith("06D"):
        return FRAME
    if key.startswith("08E") and 3 <= int(key[3:]) <= 8:
        return CENTRE
    return INSIDE


def charts(ob, points):
    x, y, z = points.T
    key = tag(ob)
    if rolled(key):
        # The wrap covers the full circumference. Put the seam on the side facing the receiver.
        dy, dz = y - 0.1906, z + 0.06
        a = np.arctan2(dz, dy)
        u, v = 820 + 1900 * (x - 0.21), 724 - 34 * a
        options = [(u, v), (u, v + 68 * np.pi), (u, v - 68 * np.pi),
                   (1741 + 4050 * dy, 724 - 4050 * dz)]
    else:
        (u, v, w, h), (cx, cz), scale = panel(key)
        # Side walls use their own strips, including the return around the opening.
        depth = y - ob.matrix_world.translation.y
        options = [(u + w / 2 + (x - cx) * scale, v + h / 2 - (z - cz) * scale),
                   (512 + 1190 * (x - 0.21), 940 - 3350 * depth),
                   (1280 + 11200 * depth, 940 - 560 * (z - 0.05)),
                   (1792 + 570 * (x - 0.21), 940 - 580 * (z - 0.05))]
    return np.stack([np.column_stack(pair) for pair in options], axis=1) / SIZE


def project(ob, points, normals):
    options = charts(ob, points)
    key = tag(ob)
    if rolled(key):
        delta = points[:, 1:] - (0.1906, -0.06)
        angle = np.arctan2(delta[:, 1], delta[:, 0])
        center = np.arctan2(normals[:, 2], normals[:, 1])
        which = np.where(angle - center > np.pi, 1, np.where(angle - center < -np.pi, 2, 0))
        which[np.abs(normals[:, 0]) > 0.7] = 3
    else:
        which = np.choose(np.abs(normals).argmax(axis=1), [2, 0, 1])
        if key in {"08C01", "08E05", "08E06"}:
            which[np.abs(normals[:, 1]) > 0.06] = 0
        if key == "08C01":
            which[normals[:, 1] < -0.97] = 3
        elif key == "06D01":
            which[which == 0] = 3
    uv = options[np.arange(len(points)), which].astype("<f4")
    assert uv.min() > 0 and uv.max() < 1, ob.name
    return uv


def export_uv(ob, points, interpolated):
    options = charts(ob, points)
    pick = np.linalg.norm(options - interpolated[:, None, :], axis=2).argmin(axis=1)
    return options[np.arange(len(points)), pick]



def finish(rect, seed, depth=None):
    """Give the long band, pressed border and rolled trim different directions of wear."""
    rng = np.random.default_rng(seed)
    w, h = rect[2:]
    shape = (h, w)
    y, x = np.indices(shape, np.float32) + 0.5
    x -= w / 2
    y -= h / 2
    grain = rng.standard_normal(shape, dtype=np.float32)
    fleck = noise(rng, shape, 2.8, 2.1)
    cloud = noise(rng, shape, 43, 34)
    brush = noise(rng, shape, 58, 1.2)
    rub = np.clip(0.68 + 0.27 * cloud + 0.14 * fleck, 0.04, 1.18)
    scuff = hairlines(rng, shape)
    tone = 1.75 * grain + 1.5 * fleck + 1.9 * cloud + 4.7 * scuff
    rough = 137 + 5 * grain + 4.1 * fleck + 6.4 * cloud - 12 * scuff
    metal = 166 + 16 * scuff
    relief = 0.034 * grain + 0.028 * fleck - 0.037 * scuff
    rgb = (51, 54, 57)
    if rect == BAND[0]:
        # Follow the dip under the lettering, both shoulders and the short flutes.
        cx, cz = BAND[1]
        u, z = x / BAND[2] + cx, cz - y / BAND[2]
        face = np.clip(np.minimum(u - 0.022, 0.285 - u) * 72, 0, 1)
        face *= np.clip(np.minimum(z + 0.005, 0.08 - z) * 120, 0, 1)
        groove = np.clip(np.minimum(0.026 - z, u - 0.3) * 100, 0, 1)
        local = (u - 0.3048 + 0.006) % 0.02918 - 0.006
        run = np.clip(np.minimum(0.023 - z, z + 0.0008) * 250, 0, 1)
        run *= np.clip(np.minimum(u - 0.301, 0.598 - u) * 180, 0, 1)
        wear = np.exp(-((local - 0.0023 - (0.023 - z)) / 0.00138)**2) * run * rub
        level = soften(depth, 2)
        dy, dx = np.gradient(level)
        rolled_edge = np.clip(np.hypot(dx, dy) - 0.112, 0, 0.5) * 2
        ridge = np.maximum(0, level - soften(level, 10))
        gloss = rub * (0.78 * rolled_edge + np.clip(ridge * 2.1, 0, 1))
        brush = brush + 0.46 * noise(rng, shape, 110, 0.96)
        trace = np.exp(-((z - 0.032 + cloud * 0.00082) / 0.00123)**2) * (1 - face)
        tone += 3.3 * brush + 10.5 * wear + 12 * face + 8 * gloss - 8 * groove + 6 * scuff + 8 * rub * trace
        rough -= 26 + 16 * wear + 10 * brush + 16 * gloss + 12 * face + 10 * trace - 11 * groove
        metal += 36 + 13 * face + 18 * gloss
        relief = 0.57 * relief + 0.027 * brush + 0.039 * wear + 0.052 * gloss + 0.02 * trace
        rgb = (71, 75, 79)
    elif rect == FRAME[0]:
        d = rim_distance(depth, 17)
        edge = np.exp(-((d - 3.2) / 2.35)**2) * rub
        fade = np.exp(-((d - 7.0) / 4.8)**2)
        tone += 19 * edge - 3.5 * fade + 1.6 * brush + 6 * scuff
        rough -= 9 + 26 * edge + 4 * brush
        metal += 4 + 35 * edge
        relief += 0.026 * brush + 0.072 * edge
        rgb = (53, 57, 61)
    elif rect == INSIDE[0]:
        # A soft line follows the two recessed fields without painting in a fixed light direction.
        d = rim_distance(depth, 21)
        ridge = np.exp(-((d - 6.5) / 2.1)**2) * rub
        valley = np.exp(-((d - 13.5) / 3.2)**2)
        tone += 2.1 * brush + 13.5 * ridge - 5.1 * valley + 3.4 * scuff
        rough += 24 - 4.8 * brush - 32 * ridge + 8 * valley
        metal += 36 * ridge - 13 * valley - 20
        relief += 0.024 * brush + 0.056 * ridge
        rgb = (52, 55, 58)
    elif rect == CENTRE[0]:
        d = rim_distance(depth, 16)
        edge = np.exp(-((d - 5.6) / 3.6)**2) * rub
        vertical = noise(rng, shape, 1.6, 40)
        tone += 10 * edge + 1.9 * vertical + 4 * scuff
        rough -= 12 + 21 * edge + 4 * vertical
        metal += 22 + 16 * edge
        relief += 0.024 * vertical + 0.047 * edge
        rgb = (69, 69, 68)
    elif rect == ROLL:
        # Arc-length coordinates continue across the light-facing half of each roll.
        dist = np.abs(x) / 1900
        margin = np.minimum(np.abs(dist - 0.40145), np.minimum(np.abs(dist - 0.07755), np.abs(dist - 0.07295)))
        witness = np.exp(-((margin - 0.0042) / 0.00185)**2)
        rim = np.exp(-((margin - 0.0018) / 0.00158)**2) * rub
        wrap = noise(rng, shape, 1.2, 44)
        satin = np.cos(x * 1.68 + 0.27 * fleck) * (0.36 + 0.64 * rub)
        wash = np.clip(0.56 + 0.22 * cloud + 0.17 * brush, 0, 1)
        center = np.clip((0.074 - dist) * 600, 0, 1)
        tone += 1.45 * satin + 2.1 * wrap + 1.6 * brush + 20 * rim - 10 * witness + 7 * wash - 9 * center
        rough -= 23 + 6 * wrap + 4 * brush + 29 * rim - 14 * witness
        metal += 28 + 21 * rim
        relief = 0.59 * relief + 0.026 * satin + 0.022 * wrap - 0.162 * witness + 0.061 * rim
        rgb = (59, 62, 65)
    elif rect in (END, ROUND[0], SPOT):
        radius = {END: 81, ROUND[0]: 94, SPOT: 64}[rect]
        r = np.hypot(x, y)
        turn = np.sin(1.68 * r + 0.21 * fleck) * rub
        lip = np.exp(-((r - radius * 0.737) / 4.3)**2) * rub
        inner = np.clip((radius * 0.63 - r) / 6.5, 0, 1)
        tone += 2.3 * turn + 16 * lip - 12 * inner
        rough -= 26 + 6 * turn + 24 * lip - 23 * inner
        metal += 34 - 22 * inner
        relief += 0.042 * turn + 0.063 * lip
        rgb = (72, 75, 78)
    elif rect == DARK:
        tone = 0.62 * tone + 1.6 * brush
        rough += 16 - 3 * brush
        metal -= 56
        relief *= 0.7
        rgb = (30, 32, 35)
    else:
        tone += 1.9 * brush
        rough -= 13 + 5 * brush
        metal += 13
        relief += 0.021 * brush
    return layers(rgb, tone, rough, metal, relief)


def make_maps(folder, objects, dg):
    maps = [np.full((SIZE[1], SIZE[0], 3), rgb, np.uint8)
            for rgb in ((45, 48, 51), (255, 137, 151), (128, 128, 255))]

    def tile(rect, seed, depth=None):
        x, y, w, h = rect
        values = finish(rect, seed, depth)
        for pixels, value in zip(maps, values, strict=True):
            pixels[y:y+h, x:x+w] = np.clip(np.rint(value), 0, 255).astype(np.uint8)

    for i, ((rect, center, scale), sign, tags) in enumerate((
            (BAND, 1, ("08C01",)), (FRAME, 1, ("06D02",)),
            (INSIDE, -1, ("08E01", "08E02")), (CENTRE, -1, ("08E05", "08E06")))):
        names = [objects[key].name for key in tags]
        tile(rect, 2400 + i, depth_map(objects.values(), dg, (names, 1, sign, center, scale, rect)))
    for i, rect in enumerate((ROUND[0], ROLL, END, SPOT, BOTTOM, SIDE, DARK)):
        tile(rect, 2404 + i)
    for name, pixels in zip(MAPS, maps, strict=True):
        if name != MAPS[2]:
            pixels = pixels.reshape(SIZE[1] // 2, 2, SIZE[0] // 2, 2, 3).mean(axis=(1, 3))
        write_png(folder / (name + ".png"), pixels)
