"""Atlas shared by the editable V15 scene and both packaged LODs. Coordinates are in art space."""
import numpy as np

from artwork import write_png

MAPS = ("SandColor", "SandFinish", "SandNormal")
SIZE = 1024


def project(name, points, axes):
    """Return top-down PNG coordinates. Choose one projection per face along the rolled edge."""
    x, y, z = points.T
    if name in ("PEQ • housing", "PEQ • nose"):
        u = np.where(axes == 0, 16 + 740 * (y + 0.315), 16 + 800 * (x + 2.43))
        v = np.choose(axes, [792 + 740 * (0.68 - z), 540 + 800 * (0.68 - z), 16 + 800 * (0.31 - y)])
    else:
        # Slightly oblique charts retain UV area on the narrow sides of the discs.
        if name == "PEQ • rubber switch":
            a, b, depth, scale, center = x + 1.89, y - 0.01, z - 0.697, 1190, 400
        elif name == "PEQ • secondary foil":
            a, b, depth, scale, center = x + 1.73, y + 0.19, z - 0.673, 1040, 640
        elif name in ("PEQ • ferrule", "PEQ • ferrule.001"):
            cx, cy = (-2.05, -0.185) if name.endswith("ferrule") else (-2.02, 0.186)
            a, b, depth, scale, center = x - cx, y - cy, z - 0.6915, 2000, 136
        else:
            assert name in ("PEQ • ferrule.002", "PEQ • ferrule.003")
            cx, cy = (-2.06, -0.3385) if name.endswith("002") else (-2.04, 0.3285)
            a, b, depth, scale, center = x - cx, z - 0.54, y - cy, 1935, 136
        u = 880 + scale * (a + 0.084 * depth)
        v = center - scale * (b + 0.041 * depth)
    uv = (np.column_stack((u, v)) / SIZE).astype("<f4")
    assert 0 < uv.min() and uv.max() < 1, name
    return uv


def make_maps(folder):
    rng = np.random.default_rng(1510)
    v, u = np.mgrid[0:SIZE, 0:SIZE].astype(float) + 0.5

    def gauss(dist, width):
        return np.exp(-np.square(dist / width))

    def noise(span):
        i, j = (u / span).astype(int), (v / span).astype(int)
        s, t = u / span - i, v / span - j
        s, t = s * s * (3 - 2 * s), t * t * (3 - 2 * t)
        a = rng.normal(size=(j.max() + 2, i.max() + 2))
        return ((1 - t) * ((1 - s) * a[j, i] + s * a[j, i + 1])
                + t * ((1 - s) * a[j + 1, i] + s * a[j + 1, i + 1]))

    def tint(base, shift):
        return np.array(base) + shift[..., None]

    grain = rng.standard_normal(u.shape)
    flecks, cloud, wash = noise(2), noise(11), noise(50)
    stipple = 0.75 * grain + 0.67 * flecks
    # The two long sides share a chart. Fade the moulded line near the short ends.
    x, y = (u - 16) / 800 - 2.43, 0.31 - (v - 16) / 800
    z = 0.68 - (v - 540) / 800
    top = v < 526
    side = (v >= 526) & (v < 782)
    curve = 0.492 - 0.046 * np.exp(-((x + 2.05) / 0.09) ** 4)
    line = (z - curve) * 800
    fade = side * np.clip(np.minimum(x + 2.33, -1.60 - x) * 22, 0, 1)
    groove = fade * gauss(line, 1.1)
    ridge = fade * gauss(line - 1.8, 1.25)
    # The old Lite trim is nearly flush. Carry the joint across both charts,
    # including where the narrow strip on the nose falls below the surface.
    joint = (x + 2.24) * 800
    groove += (side | top) * 1.85 * gauss(joint, 2.35)
    ridge += (side | top) * gauss(joint - 3.8, 1.4)
    shade = gauss(x + 2.24, 0.006) * (side | top)
    for cx, cy, radius in [(-1.89, 0.01, 0.117), (-2.05, -0.185, 0.066), (-2.02, 0.186, 0.066)]:
        shade += top * gauss(np.hypot(x - cx, y - cy) - radius, 0.009)
    # Broken raised arcs are part of the moulding, distinct from the metal trim.
    for cx, cy in [(-2.05, -0.185), (-2.02, 0.186)]:
        radial = np.hypot(x - cx, y - cy)
        arc = top * np.clip((np.abs(y - cy) - 0.026) * 180, 0, 1)
        groove += arc * gauss(radial - 0.076, 0.0017)
        ridge += arc * gauss(radial - 0.079, 0.002)
    distance = np.minimum(np.abs(y + 0.31), np.abs(y - 0.3))
    edge = top * gauss(distance - 0.008, 0.017) + side * gauss(z - 0.657, 0.016)
    rub = edge * np.clip(0.75 + cloud * 0.3 + flecks * 0.35, 0, 1.8)
    value = 2.75 * stipple + 1.45 * cloud + 1.5 * wash - 11 * shade + 5 * rub - 24 * groove + 10 * ridge
    rgb = tint((133, 114, 91), value)
    rough = 147 + 7 * stipple + 5 * cloud - 21 * rub + 15 * shade
    metal = np.zeros_like(rough)
    height = 0.060 * stipple + 0.025 * cloud - 0.35 * groove + 0.14 * ridge

    # Six shallow dark accents on the worn rim and a polished concentric highlight.
    dx, dy = u - 880, v - 136
    brass = (u > 752) & (v < 266)
    r, angle = np.hypot(dx, dy), np.arctan2(dy, dx)
    spots = gauss(r - 96, 5.7) * gauss(np.sin(3 * angle + 0.62), 0.21)
    edge = gauss(r - 101, 3) + gauss(r - 80, 2.5)
    crown = np.clip((105 - r) * 0.25, 0, 1)
    patina = np.clip(0.41 + 0.14 * cloud + 0.09 * flecks + 0.42 * edge, 0, 1)
    alloy = tint((117, 98, 75), crown * (4 * grain + 3 * cloud + 14 * edge - 98 * spots))
    alloy += crown[..., None] * ([25, 12, -13] + patina[..., None] * [2, 19, 49])
    rgb[brass] = alloy[brass]
    rough[brass] = (94 + crown * (8 * grain + 10 * cloud - 16 * edge + 52 * spots))[brass]
    metal[brass] = (198 - 90 * spots)[brass]
    height[brass] = (crown * (0.027 * grain - 3.5 * spots + 0.65 * edge + 0.04 * np.sin(2 * r)))[brass]

    rubber = (u > 752) & (v >= 266) & (v < 530)
    r = np.hypot(dx, v - 400)
    lip = gauss(r - 99, 7)
    rgb[rubber] = tint((157, 139, 114), 2 * grain + 1.3 * cloud - 35 * lip - 13 * (r / 110) ** 2)[rubber]
    rough[rubber] = (164 + 5 * grain - 25 * lip)[rubber]
    height[rubber] = (0.045 * grain - 1.25 * lip)[rubber]

    # Keep the original raised lettering. The foil only supplies a border and microprint bars.
    foil = (u > 752) & (v >= 530)
    ex, ey = np.abs(dx) - 103, np.abs(v - 640) - 30
    border = np.hypot(np.maximum(0, ex), np.maximum(0, ey)) + np.minimum(np.maximum(ex, ey), 0)
    bars = (np.abs(dx) > 92) & (np.abs(dx) < 104) & (np.abs(v - 640) < 23) & (v % 7 < 3)
    rgb[foil] = tint((59, 62, 68), 1.8 * grain + 47 * gauss(border - 9, 1.2) + 94 * bars)[foil]
    rough[foil] = (116 + 4 * grain)[foil]
    metal[foil] = 44
    height[foil] = (0.017 * grain)[foil]

    gy, gx = np.gradient(height)
    normals = np.stack((-gx, gy, np.ones_like(gx)), axis=-1)
    normals /= np.linalg.norm(normals, axis=-1, keepdims=True)
    finish = np.stack((np.full_like(rough, 255), rough, metal), axis=-1)
    for name, pixels in zip(MAPS, [rgb, finish, (normals + 1) * 127.5]):
        write_png(folder / (name + ".png"), pixels)
