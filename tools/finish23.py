"""PBR atlas for the V23 game artwork. Panel coordinates refer to the normal map in texels."""
import numpy as np

from artwork import write_png
from finish16 import hairlines, noise
from finish17 import layers
from finish18 import depth_map
from finish19 import rim_distance

GROUP = "03_Lower receiver"
EMBLEM = "53 • Insignia / blackened face"
TYPE = "55 • Type / satin face"
HEAD = "04 • Parkerized steel"
BED = "05 • Recess"
RING = "16 • Etch"
SINGLE = "15 • Screen ink"
TICKS = "24 • Laser etch / cool grey"
BOLT = "22 • Bolt black"
UV = "23 • Lettering and pins"
MAPS = ("StampColor", "StampFinish", "StampNormal")
SIZE = 1024
LEGEND = (EMBLEM, TYPE)
PAINT = (RING, SINGLE, TICKS)
PINS = (HEAD, BED)


# Centre and scale of each original, mesh-based inscription. The four text lines stay aligned.
INSCRIPTIONS = (
    ((0, 0, 368, 368), -0.0982, -0.385, 1690),
    ((368, 0, 656, 86), -0.0982, -0.5054, 1820),
    ((368, 86, 656, 282), 0.6399, -0.35425, 2530),
)
# A separate turned finish for each of the large caps, small caps, roll and cross pins.
CAPS = ([(256 * i, 368, 256, 244, 104) for i in range(4)] +
        [(170 * i, 612, 170, 168, 69) for i in range(6)] +
        [(128 * i, 780, 128, 134, 51) for i in range(4)])
SEAT = (512, 780, 148, 134, 54)
SYMBOL = (660, 780, 364, 134)
SIDES = ((0, 914, 256, 110), (256, 914, 256, 110), (512, 914, 256, 110), (768, 914, 256, 110))


def kind(ob):
    return ob.name.split(" • ")[1].split(".")[0]


def ordinal(ob):
    return int(ob.name.rsplit(".", 1)[-1]) if "." in ob.name else 0


def tile_for(ob):
    if ob.name.startswith("05L"):
        line = int(ob.name.split()[2])
        return INSCRIPTIONS[0 if line <= 2 else 1 if line == 3 else 2][0]
    if ob.name.startswith("Mark •"):
        return SYMBOL
    k, i = kind(ob), ordinal(ob)
    if k in {"bed", "dimple"}:
        return SEAT[:4]
    if k == "head":
        r = (0, 1, 4, 5, 2, 3, 6, 7)[i]
    else:
        r = i + (8 if k == "roll pin" else 10)
    return CAPS[r][:4]


def charts(ob, points):
    """The graphics use their original outlines. Only the visible faces of the lettering are mapped."""
    x, y, z = points.T
    u, v, w, h = tile = tile_for(ob)
    if ob.name.startswith("05L"):
        _, cx, cz, scale = next(row for row in INSCRIPTIONS if row[0] == tile)
        # Give the unpainted vertical walls their own projections for later editing.
        d = (y - ob.matrix_world.translation.y) * 1300
        a, b = (x - cx) * scale, (z - cz) * scale
        options = [(u + w / 2 + a, v + h / 2 - b),
                   (128 + 108 * d, 969 - 84 * b / h), (384 + 216 * a / w, 969 - 42 * d)]
        return np.stack([np.column_stack(pair) for pair in options], axis=1) / SIZE

    cx, cy, cz = ob.matrix_world.translation
    mark = tile == SYMBOL
    if mark:
        # Sample different patches on either side of the receiver.
        u += (85 if cy > 0 else -85) + 34 * (cx - 0.94) / 0.12
        radius, scale = 0.026, 2020
    else:
        radius = max(abs(p.co.x) for p in ob.data.vertices) * ob.delta_scale.x
        cap = SEAT if tile == SEAT[:4] else next(t for t in CAPS if t[:4] == tile)
        scale = cap[4] / radius
    a = (x - cx) / radius
    b = (z - cz) / radius
    d = (y - cy) / (max(abs(p.co.y) for p in ob.data.vertices) * ob.delta_scale.y)
    offset = 512 if mark else 0
    faces = [(u + w / 2 + (x - cx) * scale, v + h / 2 - (z - cz) * scale),
             (offset + 128 + 108 * d, 969 - 42 * b), (offset + 384 + 108 * a, 969 - 42 * d)]
    return np.stack([np.column_stack(pair) for pair in faces], axis=1) / SIZE


def project(ob, points, normals):
    options = charts(ob, points)
    which = np.choose(np.abs(normals).argmax(axis=1), [1, 0, 2])
    if ob.name.startswith("05L"):
        which[np.abs(normals[:, 1]) > 0.5] = 0
    uv = options[np.arange(len(points)), which].astype("<f4")
    assert uv.min() > 0 and uv.max() < 1, ob.name
    return uv


def export_uv(ob, points, interpolated):
    options = charts(ob, points)
    which = np.linalg.norm(options - interpolated[:, None, :], axis=2).argmin(axis=1)
    return options[np.arange(len(points)), which]


def finish(rect, seed, role, radius=None, depth=None):
    """Keep the relief local to each stroke and the grain local to each turned face."""
    rng = np.random.default_rng(seed)
    w, h = rect[2:4]
    shape = (h, w)
    y, x = np.indices(shape, np.float32) + 0.5
    x -= w / 2
    y -= h / 2
    grain = rng.standard_normal(shape, dtype=np.float32)
    fleck = noise(rng, shape, 2.4, 2.4)
    cloud = noise(rng, shape, 17, 21)
    brush = noise(rng, shape, 24, 1.4)
    rub = np.clip(0.77 + 0.18 * cloud + 0.18 * fleck, 0.16, 1.22)
    scuff = hairlines(rng, shape)
    shade = 1.7 * grain + 1.55 * fleck + 1.5 * cloud + 5.3 * scuff
    rough = 144 + 4.8 * grain + 4.1 * fleck + 5.3 * cloud - 13 * scuff
    metal = 147 + 12 * scuff
    relief = 0.042 * grain + 0.026 * fleck - 0.048 * scuff
    rgb = (45, 48, 53)
    if role in LEGEND:
        d = rim_distance(depth, 12)
        band = np.exp(-((d - 2.1) / 1.43)**2) * rub
        stroke = np.clip((d - 2.4) / 6, 0, 1)
        if role == EMBLEM:
            # Leave the V05 outline and bevel visible along a cooler, brushed centre.
            r = np.hypot(x, y)
            gloss = np.exp(-((r - 159) / 4.5)**2) * rub
            brush = np.where(r > 135, np.sin(r * 1.37 + fleck * 0.18), brush)
            shade += 2.1 * brush + 11 * band - 3.1 * stroke + 8 * gloss
            rough -= 15 + 4.3 * brush + 22 * band + 10 * gloss
            metal += 27 + 21 * band
            relief += 0.029 * brush + 0.047 * band - 0.08 * stroke
            rgb = (75, 79, 81)
        else:
            shade += 1.1 * brush + 5.5 * stroke - 6.7 * band
            rough += 4 + 2.5 * brush - 14 * band
            metal -= 41 - 23 * band
            relief = 0.65 * relief + 0.02 * brush - 0.04 * stroke
            rgb = (103, 106, 106)
    elif role == HEAD:
        # Fine turning lines break up the highlight, with a thinner score on the larger heads.
        r = np.hypot(x, y)
        tau = r / radius
        turn = np.sin(1.52 * r + fleck * 0.32 + 0.17 * cloud)
        turn *= np.clip(0.49 + 0.16 * fleck + 0.16 * cloud, 0.08, 0.9)
        turn *= 0.6 + 0.4 * np.clip(tau * 2, 0, 1)
        rim = np.exp(-((tau - 0.865) * radius / 3.1)**2) * rub
        inside = np.exp(-((tau - 0.807) * radius / 1.71)**2)
        spun = np.clip((0.82 - tau) * 31, 0, 1)
        gain = {104: 1, 69: 0.66, 51: 0.24}[radius]
        shade += 1.8 * turn + 1.12 * brush + 13 * rim + 5.2 * scuff - gain * (14 * inside + 4.6 * spun)
        rough -= 21 + 6 * turn + 4 * brush + 22 * rim - 20 * inside * gain
        metal += 55 + 18 * rim - 26 * inside * gain
        relief = 0.67 * relief + 0.049 * turn + 0.009 * brush + 0.082 * rim - gain * (0.251 * inside + 0.12 * spun)
        rgb = (71, 73, 75) if radius != 51 else (56, 58, 61)
    elif role == BED:
        r = np.hypot(x, y) / radius
        lip = np.exp(-((r - 0.918) * 22)**2) * rub
        shade += 1.3 * brush + 9 * lip - 5 * (r < 0.82)
        rough += 11 - 24 * lip
        metal -= 19 - 27 * lip
        relief += 0.06 * lip
        rgb = (34, 37, 41)
    elif role == "paint":
        shade += 1.6 * grain + 1.4 * brush - 4 * np.maximum(0, cloud)
        rough += 18 - 2 * brush
        metal -= 62
        relief *= 0.68
        rgb = (178, 179, 176)
    else:
        shade += 1.5 * brush
        rough -= 9 + 3.2 * brush
        metal += 28
        relief += 0.018 * brush
    return layers(rgb, shade, rough, metal, relief)


def make_maps(folder, targets, dg):
    maps = [np.full((SIZE, SIZE, 3), rgb, np.uint8)
            for rgb in ((43, 46, 51), (255, 143, 147), (128, 128, 255))]

    def tile(rect, seed, role, **options):
        x, y, w, h = rect
        values = finish(rect, seed, role, **options)
        for pixels, value in zip(maps, values, strict=True):
            pixels[y:y+h, x:x+w] = np.clip(np.rint(value), 0, 255).astype(np.uint8)

    for i, (rect, cx, cz, scale) in enumerate(INSCRIPTIONS):
        names = [o.name.split(".")[0] for o in targets if tile_for(o) == rect]
        depth = depth_map(targets, dg, (names, 1, -1, (cx, cz), scale, rect))
        tile(rect, 2300 + i, EMBLEM if i == 0 else TYPE, depth=depth)
    for i, spec in enumerate(CAPS):
        tile(spec[:4], 2303 + i, HEAD, radius=spec[4])
    tile(SEAT[:4], 2317, BED, radius=SEAT[4])
    tile(SYMBOL, 2318, "paint")
    for i, rect in enumerate(SIDES):
        tile(rect, 2319 + i, "metal" if i < 2 else "paint")
    for name, pixels in zip(MAPS, maps, strict=True):
        if name != MAPS[2]:
            pixels = pixels.reshape(SIZE // 2, 2, SIZE // 2, 2, 3).mean(axis=(1, 3))
        write_png(folder / (name + ".png"), pixels)
