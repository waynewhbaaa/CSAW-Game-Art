"""Graphite surfaces for the V22 game artwork. Use Blender coordinates and atlas texels."""
import numpy as np

from artwork import write_png
from finish16 import hairlines, noise
from finish17 import layers, ridges
from finish18 import depth_map, projection
from finish19 import rim_distance, ring
from finish20 import wrap

GROUP = "03_Lower receiver"
GUARD = "Guard • lower arc"
PAD = "Release • pad"
BARS = "Release • grooves"
PLATE = "Release • rear fence"
LEVER = "Catch • lever"
CAP = "Catch • pivot"
TRIM = "Catch • fence"
MAPS = ("ContourColor", "ContourFinish", "ContourNormal")
SIZE = 1024
# Two independent sides of the bow, then the faces surrounding the button on each side.
PANELS = (
    ((GUARD,), 1, 1, (0.61445, -0.7075), 686, (0, 0, 512, 264)),
    ((GUARD,), 1, -1, (0.61445, -0.7075), 686, (512, 0, 512, 264)),
    ((PAD,), 1, 1, (0.29, -0.42), 2200, (0, 264, 210, 386)),
    ((BARS,), 1, 1, (0.29, -0.42), 3000, (210, 264, 220, 386)),
    ((PLATE,), 1, 1, (0.29, -0.43242), 1270, (430, 264, 256, 386)),
    ((TRIM,), 1, -1, (0.25526, -0.36576), 1150, (686, 264, 338, 386)),
    ((LEVER,), 1, -1, (0.2295, -0.4435), 1510, (0, 650, 470, 130)),
    ((CAP,), 1, -1, (0.33, -0.4435), 1965, (470, 650, 222, 222)),
)


def panel_for(ob):
    return next(p for p in PANELS if ob.name in p[0])


def charts(ob, points):
    x, y, z = points.T
    if ob.name == GUARD:
        # The concealed upper end carries the one seam of the continuous perimeter strip.
        u, v = wrap(ob, points), 948 - 715 * y
        options = [projection(p, x, y, z) for p in PANELS[:2]]
        options.extend([(u, v), (u + 960, v), (u - 960, v)])
    else:
        panel = panel_for(ob)
        cx, cz = panel[3]
        h = y - ob.matrix_world.translation.y
        options = [(720 + 990 * h, 761 - 625 * (z - cz)),
                   (881 + 810 * (x - cx), 761 - 625 * (z - cz)),
                   (235 + 1280 * (x - cx), 826 - 1610 * h),
                   projection(panel, x, y, z)]
    return np.stack([np.column_stack(pair) for pair in options], axis=1) / SIZE


def project(ob, points, normals):
    options = charts(ob, points)
    if ob.name == GUARD:
        index = np.where(normals[:, 1] > 0.5, 0, np.where(normals[:, 1] < -0.5, 1, 2))
        for p in ob.data.polygons:
            loops = np.array(p.loop_indices)
            if index[loops[0]] == 2 and np.ptp(options[loops, 2, 0]) > 0.5:
                index[loops[options[loops, 2, 0] < 0.5]] = 3
    else:
        index = np.abs(normals).argmax(axis=1)
        index[panel_for(ob)[2] * normals[:, 1] > 0.6] = 3
    uv = options[np.arange(len(points)), index].astype("<f4")
    assert uv.min() > 0 and uv.max() < 1, ob.name
    return uv


def export_uv(ob, points, interpolated):
    options = charts(ob, points)
    index = np.linalg.norm(options - interpolated[:, None, :], axis=2).argmin(axis=1)
    uv = options[np.arange(len(index)), index]
    if ob.name == GUARD:
        # Stabilise the bevel interpolation to a fraction of a texel on the wrapped strip.
        scale = SIZE * 256
        edge = index >= 2
        uv[edge] = np.rint(interpolated[edge] * scale) / scale
    return uv


def finish(shape, seed, name, depth=None):
    """Vary the coating along the measured edges, independently of the lighting."""
    rng = np.random.default_rng(seed)
    y, x = np.indices(shape, dtype=np.float32) + 0.5
    x -= shape[1] / 2
    y -= shape[0] / 2
    peen = noise(rng, shape, 2.2, 2.1)
    grain = 0.57 * rng.standard_normal(shape, dtype=np.float32) + 0.66 * peen
    cloud = noise(rng, shape, 24, 17)
    rub = np.clip(0.76 + 0.21 * cloud + 0.16 * peen, 0.09, 1.32)
    brush = noise(rng, shape, 23, 1.2)
    high, low, dx, dy = ridges(depth) if depth is not None else (0, 0, 0, 0)
    bright = high * rub
    scuffs = hairlines(rng, shape) * np.clip(0.37 + high + 0.13 * cloud, 0, 1)
    shade = 2.1 * grain + 1.3 * cloud + 8.9 * bright - 5 * low + 7 * scuffs
    rough = 144 + 5.5 * grain + 5 * cloud - 21 * bright + 9 * low - 15 * scuffs
    metal = 144 + 27 * bright + 10 * scuffs
    relief = 0.058 * grain * (1 - 0.37 * high) - 0.055 * scuffs
    rgb = (44, 47, 51)
    if name in {GUARD, PLATE, TRIM, PAD, LEVER}:
        d = rim_distance(depth, 18)
        edge = np.exp(-((d - 4.6) / 2.9)**2) * rub
        shade += 7.9 * edge
        rough -= 18 * edge
        metal += 13 * edge
        relief += 0.041 * edge
    if name == GUARD:
        # A narrow, interrupted glint under the inner curve, darker towards the two ends.
        arc = np.exp(-((x + 17) / 158)**6) * np.clip((y + 19) / 37, 0, 1)
        track = np.exp(-((d - 11.3) / 1.8)**2) * arc
        shade += 0.68 * brush + 3.6 * arc * edge - 4.2 * track
        rough += 1 - 2.6 * brush - 9 * arc * edge + 6.7 * track
        relief += 0.011 * brush - 0.086 * track
        rgb = (46, 49, 54)
    elif name == PLATE:
        # Seat the button visually in the backing plate without changing the receiver.
        liner = ring(x, y + 15.77, 118, 214, 43, 3.5)
        rim = ring(x, y + 15.77, 130, 226, 49, 2.2)
        shade += -15 * liner + 7.7 * rim * rub
        rough += 14 * liner - 16 * rim
        relief += -0.29 * liner + 0.095 * rim
        rgb = (45, 48, 53)
    elif name == PAD:
        # The recessed lines around the eight separate crests follow their actual footprints.
        pitch = 0.0152 * 0.978 * 2200
        valley = sum(ring(x, y - (i - 3.5) * pitch, 140.6, 17.5, 4.1, 2.45) for i in range(8))
        shade += 1.32 * brush - 10.4 * valley
        rough -= 4.5 + 3.7 * brush - 12 * valley
        relief += 0.022 * brush - 0.116 * valley
        metal += 12
        rgb = (46, 49, 54)
    elif name == BARS:
        pitch = 0.0152 * 0.978 * 3000
        crest = np.exp(-((np.abs(y % pitch - pitch / 2) - 7.5) / 2.4)**2)
        satin = np.exp(-(x / 74)**4 - ((y - 18) / 108)**4) * rub
        shade += 1.8 * brush + 8.8 * crest * rub + 5 * satin
        rough -= 13 + 6.2 * brush + 16 * satin + 12 * crest
        relief = 0.51 * relief + 0.038 * brush + 0.044 * crest
        metal += 40 + 9 * satin
        rgb = (56, 59, 63)
    elif name == LEVER:
        inset = ring(x + 3, y, 388, 59, 25, 1.95)
        roundel = np.exp(-((np.hypot(x - 151.76, y) - 77) / 3.8)**2)
        shade += 1.81 * brush - 7.3 * inset - 8 * roundel
        rough += -7 - 5.3 * brush + 10 * inset + 10 * roundel
        relief += 0.028 * brush - 0.154 * inset - 0.121 * roundel
        metal += 19
        rgb = (49, 52, 56)
    elif name == CAP:
        r = np.hypot(x, y)
        turn = np.sin(1.73 * r + 0.32 * peen)
        lip = np.exp(-((r - 82.3) / 3.3)**2)
        score = np.exp(-((r - 76.4) / 1.9)**2)
        field = np.clip((74 - r) / 6, 0, 1)
        shade += 10.1 * lip * rub - 11 * score + 2.11 * turn - 3 * field
        rough -= 16 + 17 * lip - 10 * score + 4.7 * turn - 6 * field
        metal += 43
        relief = 0.48 * relief + 0.044 * turn + 0.098 * lip - 0.28 * score
        rgb = (54, 57, 61)
    elif name == TRIM:
        rough += 4
        rgb = (43, 46, 50)
    else:
        shade += 0.61 * brush
    return layers(rgb, shade, rough, metal, relief, 0.25 * dx, 0.25 * dy)


def perimeter():
    """Follow the arc with the grain, wrapping both margins through the hidden seam."""
    shape = (152, 960)
    rng = np.random.default_rng(2220)
    y, x = np.indices(shape, dtype=np.float32) + 0.5
    y -= shape[0] / 2
    grain = rng.standard_normal(shape, dtype=np.float32)
    brush = noise(rng, shape, 21, 1.35)
    fleck = noise(rng, shape, 2.4, 2.1)
    haze = noise(rng, shape, 19, 16)
    weight = np.clip(np.minimum(x, 960 - x) / 47, 0, 1)
    for field in (brush, fleck, haze):
        field *= weight
        field += (1 - weight) * np.roll(field, 480, axis=1)
    edge = np.exp(-((np.abs(y) - 56.4) / 5.3)**2)
    wear = np.exp(-((x - 222) / 103)**4 - (y / 51)**4)
    under = np.exp(-((x - 571) / 87)**4 - ((y + 8) / 49)**4)
    shade = grain + 1.25 * brush + 1.37 * fleck + 1.2 * haze + 6 * edge + 4.5 * wear + 2.3 * under
    rough = 141 + 3.6 * grain + 5.3 * brush + 4 * haze + 4 * fleck - 14 * wear - 7 * under - 19 * edge
    relief = 0.033 * grain + 0.03 * fleck + 0.024 * brush
    metal = 151 + 12 * wear + 19 * edge
    columns = (np.arange(SIZE) - 32) % 960
    return layers((44, 47, 52), shade[:, columns], rough[:, columns], metal[:, columns], relief[:, columns])


def make_maps(folder, objects, dg):
    maps = [np.full((SIZE, SIZE, 3), rgb, np.uint8)
            for rgb in ((43, 46, 51), (255, 143, 147), (128, 128, 255))]

    def tile(x, y, values):
        for pixels, value in zip(maps, values, strict=True):
            h, w = value.shape[:2]
            pixels[y:y+h, x:x+w] = np.clip(np.rint(value), 0, 255).astype(np.uint8)

    for i, panel in enumerate(PANELS):
        x, y, w, h = panel[-1]
        depth = depth_map(objects, dg, panel)
        tile(x, y, finish((h, w), 2200 + i, panel[0][0], depth))
    tile(0, 780, finish((92, 470), 2211, "returns"))
    tile(692, 650, finish((222, 332), 2212, "returns"))
    tile(0, 872, perimeter())
    for name, pixels in zip(MAPS, maps, strict=True):
        if name != MAPS[2]:
            pixels = pixels.reshape(SIZE // 2, 2, SIZE // 2, 2, 3).mean(axis=(1, 3))
        write_png(folder / (name + ".png"), pixels)
