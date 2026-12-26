"""Relief atlas for the animated V21 selector and paddle. Coordinates are artwork units and texels."""
import numpy as np

from artwork import write_png
from finish16 import hairlines, noise
from finish17 import layers, ridges
from finish18 import depth_map, projection
from finish19 import rim_distance, ring

SELECTOR = "22_Selector"
PADDLE = "12_Bolt catch"
MAPS = ("ReliefColor", "ReliefFinish", "ReliefNormal")
SIZE = 1024

# Each entry gives a front projection, its centre, pixel density and atlas bounds.
# The selector gets a separate wear pattern on each side but shares the two small round details.
PANELS = (
    (("Selector • pointer",), 1, 1, (1.00156, -0.38054), 1820, (0, 0, 512, 212)),
    (("Selector • pointer",), 1, -1, (1.00156, -0.38054), 1820, (512, 0, 512, 212)),
    (("Selector • handle",), 1, 1, (1.05063, -0.37955), 2200, (0, 212, 368, 136)),
    (("Selector • handle",), 1, -1, (1.05063, -0.37955), 2200, (368, 212, 368, 136)),
    (("Selector • index",), 1, 1, (0.89482, -0.38), 6650, (736, 212, 288, 136)),
    (("Selector • traction",), 1, 1, (1.05496, -0.37962), 3500, (0, 348, 368, 176)),
    (("Selector • traction",), 1, -1, (1.05496, -0.37962), 3500, (368, 348, 368, 176)),
    (("Socket head",), 1, 1, (0.94, -0.38), 2190, (736, 348, 144, 176)),
    (("Paddle • pin",), 1, -1, (0.3331, -0.3424), 3150, (880, 348, 144, 176)),
    (("Paddle • thumb plate",), 1, -1, (0.32843, -0.128), 1680, (0, 524, 288, 324)),
    (("Paddle • raised face",), 1, -1, (0.3295, -0.1235), 1920, (288, 524, 276, 324)),
    (("Paddle • serrations",), 1, -1, (0.32955, -0.12338), 2370, (564, 524, 332, 324)),
    (("Paddle • neck rib",), 1, -1, (0.3334, -0.274), 2060, (896, 524, 128, 324)),
    (("Paddle • pivot",), 1, -1, (0.33, -0.342), 1680, (0, 848, 158, 176)),
    (("Paddle • stem",), 1, -1, (0.33, -0.28236), 713, (158, 848, 96, 176)),
    (("Selector • stepped drum",), 1, 1, (0.94, -0.38), 1190, (254, 848, 172, 176)),
)


def piece(ob):
    return ob.name.split(" • ")[-1].split(".")[0]


def panel_for(ob):
    panels = [p for p in PANELS if ob.name.split(".")[0] in p[0]]
    assert len(panels) in (1, 2)
    return panels[-1] if ob.matrix_world.translation.y < 0 else panels[0]


def charts(ob, points):
    """Use three projections on an unmarked swatch for returns and the hidden back."""
    x, y, z = points.T
    panel = panel_for(ob)
    u, v = projection(panel, x, y, z)
    x0, z0 = panel[3]
    h = y - ob.matrix_world.translation.y
    if piece(ob) == "index":
        # Side walls stay in the warm white field around the paint mark.
        options = [(753 + 2300 * h, 280 - 3400 * (z - z0)),
                   (880 + 3900 * (x - x0), 229 - 1700 * (z - z0)),
                   (880 + 3100 * (x - x0), 331 - 3200 * h)]
    else:
        options = [(500 + 2380 * h, 936 - 700 * (z - z0)),
                   (687 + 790 * (x - x0), 936 - 700 * (z - z0)),
                   (911 + 790 * (x - x0), 936 - 2680 * h)]
    options.append((u, v))
    return np.stack([np.column_stack(pair) for pair in options], axis=1) / SIZE


def project(ob, points, normals):
    options = charts(ob, points)
    index = np.abs(normals).argmax(axis=1)
    side = np.sign(ob.matrix_world.translation.y)
    index[side * normals[:, 1] > 0.65] = 3
    uv = options[np.arange(len(index)), index].astype("<f4")
    assert 0 < uv.min() and uv.max() < 1, ob.name
    return uv


def export_uv(ob, points, interpolated):
    options = charts(ob, points)
    index = np.linalg.norm(options - interpolated[:, None, :], axis=2).argmin(axis=1)
    return options[np.arange(len(index)), index]


def finish(shape, seed, kind, depth=None):
    """Keep the rolled edges, satin rib tops and the matte fields distinct in the same light."""
    rng = np.random.default_rng(seed)
    y, x = np.indices(shape, dtype=np.float32) + 0.5
    x -= shape[1] / 2
    y -= shape[0] / 2
    grain = rng.standard_normal(shape, dtype=np.float32)
    peen = noise(rng, shape, 2.0, 2.15)
    haze = noise(rng, shape, 15, 17)
    along = kind in {"traction", "neck rib", "stem"}
    brush = noise(rng, shape, 1.18, 21) if along else noise(rng, shape, 22, 1.18)
    fine = 0.54 * grain + 0.72 * peen
    if kind == "index":
        # Quiet, warm paint on both sides of the selector, including the very narrow returns.
        tint = 2.4 * fine + 1.6 * haze
        return layers((204, 203, 192), tint, 155 + 6 * fine + 5 * haze, 0, 0.036 * fine)

    high, low, dx, dy = ridges(depth) if depth is not None else (0, 0, 0, 0)
    rub = np.clip(0.77 + 0.26 * haze + 0.19 * peen, 0.12, 1.4)
    polished = high * rub
    lines = hairlines(rng, shape) * np.clip(0.44 + 0.2 * haze + 0.68 * high, 0, 1.23)
    shade = 1.95 * fine + 1.12 * haze + 11.8 * polished - 5 * low + 7.7 * lines
    rough = 142 + 5 * fine + 5 * haze - 26 * polished + 7 * low - 14 * lines
    metal = 147 + 31 * polished + 13 * lines
    relief = 0.06 * fine * (1 - 0.36 * high) - 0.05 * lines + 0.01 * brush
    rgb = (43, 46, 51)
    if kind in {"pointer", "thumb plate", "handle", "raised face", "stem", "neck rib"}:
        d = rim_distance(depth, 19)
        lip = np.exp(-((d - 4.2) / 2.4)**2) * rub
        border = np.exp(-((d - 10.3) / 1.46)**2)
        shade += 9 * lip - 5.8 * border + 0.84 * brush
        rough += -17 * lip + 8 * border - 2.9 * brush
        relief += 0.058 * lip - 0.145 * border
    if kind == "pointer":
        # Subtle recessed keyline around the painted dash and the centre disc.
        r = np.hypot(x + 112.04, y + 0.98)
        groove = np.exp(-((r - 59.2) / 1.74)**2)
        dash = ring(x + 194.27, y + 0.98, 56.4, 22.0, 8.0, 1.46)
        shade += 4.8 * np.exp(-((r - 62.4) / 2.1)**2) * rub - 9 * groove - 7 * dash
        rough += 15 * groove + 6 * dash - 2
        relief -= 0.21 * groove + 0.18 * dash
        heel = np.exp(-((x - 206) / 39)**2) * np.exp(-((d - 5) / 4)**2) * rub
        shade += 11 * heel
        rough -= 15 * heel
        rgb = (45, 48, 52)
    elif kind in {"handle", "raised face"}:
        # Darken the narrow troughs next to each ridge, without painting an illumination direction.
        vertical = kind == "handle"
        u, v = (x - 9.53, y - 0.15) if vertical else (y + 0.23, x - 0.096)
        pitch = 38.72 if vertical else 30.2
        half = 8.7 if vertical else 7.4
        n = 6 if vertical else 8
        trough = np.zeros(shape, np.float32)
        lengths = (42.15,) * n if vertical else (77.9, 96.1, 104.3, 106.5, 106.5, 104.3, 96.1, 77.9)
        for i, end in enumerate(lengths):
            off = u - (i - (n - 1) / 2) * pitch
            trough += ring(off, v, half * 2 + 1.4, end * 2 + 1.4, half, 2.9)
        shade += 1.15 * brush - 10.2 * trough
        rough += 8 * trough - 3.1 * brush + 1
        relief += 0.023 * brush - 0.132 * trough
        rgb = (51, 54, 57) if vertical else (44, 46, 50)
    elif kind in {"traction", "serrations"}:
        # Break up the sheen on each raised stroke and carry the grain along its length.
        vertical = kind == "traction"
        u, v = (x, y) if vertical else (y, x)
        pitch = 61.6 if vertical else 37.28
        across = np.abs(u % pitch - pitch / 2)
        crest = np.exp(-((across - (8.6 if vertical else 5.9)) / 2.44)**2)
        pressure = np.exp(-(v / (44 if vertical else 101))**4) * np.clip(0.62 + 0.22 * haze, 0, 1)
        wear = np.exp(-((rim_distance(depth, 11) - 3.4) / 2.15)**2) * rub
        trace = np.exp(-((np.abs(v) - (52 if vertical else 115)) / 6.3)**2) * rub
        shade += 2.29 * brush + 6.4 * pressure + 11 * crest * rub + 11 * wear + 9 * trace
        rough -= 6 + 12 * pressure + 11 * crest + 13 * wear + 5.7 * brush + 15 * trace
        metal += 33 + 16 * pressure
        relief = 0.54 * relief + 0.041 * brush + 0.066 * crest + 0.037 * wear
        rgb = (57, 60, 64) if vertical else (54, 57, 61)
    elif kind in {"Socket head", "pin", "pivot", "stepped drum"}:
        r = np.hypot(x, y)
        turned = np.sin(1.91 * r + 0.43 * peen)
        radius = {"Socket head": 50, "pin": 47, "pivot": 55, "stepped drum": 62}[kind]
        rim = np.exp(-((r - radius) / 1.85)**2)
        score = np.exp(-((r - radius + 3.7) / 1.28)**2)
        shade += 8.6 * rim * rub - 5.6 * score + 1.91 * turned
        rough -= 12 + 17 * rim - 7 * score + 5 * turned
        metal += 42
        relief = 0.46 * relief + 0.045 * turned - 0.128 * score
        rgb = (57, 60, 64) if kind in {"pin", "Socket head"} else (41, 43, 47)
    elif kind == "neck rib":
        shade += 1.97 * brush
        rough -= 8 + 4.8 * brush
        relief += 0.026 * brush
        metal += 23
        rgb = (50, 53, 57)
    elif kind == "sides":
        rough += 3
        shade += 0.49 * brush
    return layers(rgb, shade, rough, metal, relief, 0.29 * dx, 0.29 * dy)


def make_maps(folder, objects, dg):
    maps = [np.full((SIZE, SIZE, 3), rgb, np.uint8)
            for rgb in ((43, 46, 51), (255, 143, 147), (128, 128, 255))]

    def tile(x, y, values):
        for pixels, value in zip(maps, values, strict=True):
            h, w = value.shape[:2]
            pixels[y:y+h, x:x+w] = np.clip(np.rint(value), 0, 255).astype(np.uint8)

    for i, panel in enumerate(PANELS):
        x, y, w, h = panel[-1]
        face, = (ob for ob in objects if ob.name.split(".")[0] in panel[0]
                 and ob.matrix_world.translation.y * panel[2] > 0)
        depth = depth_map([face], dg, panel)
        tile(x, y, finish((h, w), 2100 + i, piece(face), depth))
    tile(426, 848, finish((176, 598), 2116, "sides"))
    for name, pixels in zip(MAPS, maps, strict=True):
        if name != MAPS[2]:
            pixels = pixels.reshape(SIZE // 2, 2, SIZE // 2, 2, 3).mean(axis=(1, 3))
        write_png(folder / (name + ".png"), pixels)
