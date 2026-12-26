"""Atlas for the four previously untextured modules. Pixel units refer to the normal map."""
import numpy as np

from artwork import write_png
from finish16 import hairlines, noise
from finish17 import layers

UV = "26 • Small parts"
MAPS = ("DetailColor", "DetailFinish", "DetailNormal")
SIZE = (2048, 1024)
SHELL = (0, 0, 848, 404)
FACE = (848, 0, 400, 404)
BROAD = (1248, 0, 456, 524)
BUTTON = (1704, 0, 344, 344)
RECESS = (1704, 344, 344, 180)
ROLL = (0, 404, 762, 620)
DISC = (762, 404, 320, 320)
LAMP = (762, 724, 300, 300)
LIGHT = (1062, 724, 186, 300)
INSIDE = (1082, 404, 166, 320)
PIN = (1248, 524, 800, 500)


def part(ob):
    return ob.name.split(" • ")[1].split(".")[0]


def limits(ob):
    xyz = np.array([ob.matrix_local @ v.co for v in ob.data.vertices])
    return (xyz.min(0) + xyz.max(0)) * 0.5, np.maximum(np.ptp(xyz, axis=0) * 0.5, 1e-5)


def charts(ob, points):
    """Work in parent space so hidden, animated groups keep their full precision."""
    group = int(ob.parent.name[:2])
    key = part(ob)
    center, extent = limits(ob)
    x, y, z = (points - center).T
    a, b, c = ((points - center) / extent).T
    if group == 8:
        # A separate planar projection for the end prevents radial grain from pinching.
        disc = INSIDE if key == "inset" else FACE
        scale = 1160 if disc == INSIDE else 1540
        edge = INSIDE if key == "inset" else SHELL
        tx = x * (1470 if edge == SHELL else 1290)
        options = [(disc, y * scale, z * scale), (edge, tx, z * 1460), (edge, tx, y * 1413)]
    elif group == 14:
        # The crown and the small medallion each have their own centre of rotation.
        if ob.name.startswith(("Crown", "Foot")) and key != "thin top wing":
            options = [(PIN, b * 357, z * 3530), (PIN, a * 357, z * 3530), (BUTTON, a * 148, b * 148)]
        elif key in {"round medallion", "recessed bezel", "debossed star"}:
            options = [(RECESS, b * 46, c * 72), (BUTTON, x * 3330, z * 3330), (RECESS, a * 82, b * 46)]
        elif key == "central highlight":
            options = [(BUTTON, b * 148, c * 148), (RECESS, a * 84, c * 72), (RECESS, a * 84, b * 72)]
        else:
            options = [(BROAD, y * 1040, z * 1280), (BROAD, x * 1130, z * 1280),
                       (BROAD, x * 1130, y * 1050)]
    elif group == 18:
        if key == "remote glow":
            options = [(LIGHT, b * 68, c * 126), (LIGHT, a * 68, c * 126), (LAMP, a * 128, b * 128)]
        elif key == "exit glass":
            options = [(LAMP, b * 128, c * 128), (LIGHT, a * 68, c * 126), (LIGHT, a * 68, b * 126)]
        else:
            options = [(LIGHT, b * 60, c * 112), (LIGHT, a * 68, c * 98), (LIGHT, a * 68, b * 98)]
    else:
        assert group == 21
        # One continuous brush direction around the brass. Duplicate the branch at the cut.
        angle = np.arctan2(z, y)
        options = [(DISC, y * 3910, z * 3910)]
        options += [(ROLL, points[:, 0] * 3790, (angle + step) * (255 / np.pi))
                    for step in (0, 2 * np.pi, -2 * np.pi)]
    pixels = [np.column_stack((l + w * 0.5 + u, t + h * 0.5 - v)) for (l, t, w, h), u, v in options]
    return [rect for rect, _, _ in options], np.stack(pixels, axis=1) / SIZE


def paint(ob):
    mesh = ob.data
    assert mesh.users == 1 and not mesh.uv_layers
    pos = np.array([ob.matrix_local @ v.co for v in mesh.vertices])
    points = pos[[loop.vertex_index for loop in mesh.loops]]
    lengths = [f.loop_total for f in mesh.polygons]
    norms = np.array([ob.matrix_local.to_3x3() @ f.normal for f in mesh.polygons])
    idx = np.repeat(np.abs(norms).argmax(axis=1), lengths)
    if ob.parent.name.startswith("21_"):
        starts = [f.loop_start for f in mesh.polygons]
        relative = points - limits(ob)[0]
        angle = np.arctan2(relative[:, 2], relative[:, 1])
        face = np.add.reduceat(relative, starts, axis=0)
        delta = angle - np.repeat(np.arctan2(face[:, 2], face[:, 1]), lengths)
        idx = np.where(idx == 0, 0, np.where(delta < -np.pi, 2, np.where(delta > np.pi, 3, 1)))
    _, options = charts(ob, points)
    uv = options[np.arange(len(idx)), idx].astype("<f4")
    assert 0 < uv.min() and uv.max() < 1, ob.name
    uv[:, 1] = 1 - uv[:, 1]
    mesh.uv_layers.new(name=UV).data.foreach_set("uv", uv.ravel())
    mesh.update()


def export_uv(ob, points, interpolated):
    _, options = charts(ob, points)
    idx = np.linalg.norm(options - interpolated[:, None, :], axis=2).argmin(axis=1)
    # At the centre of a radial cap two projections can land on the same
    # fraction of a texel. Use a consistent axis when interpolation noise
    # would otherwise change their order (less than 0.007 pixels).
    rows = np.arange(len(idx))
    same = np.linalg.norm(options - options[rows, idx, None, :], axis=2) < 3e-6
    return options[rows, same.argmax(axis=1)]


def grain(tile, seed):
    rng = np.random.default_rng(seed)
    w, h = tile[2:]
    v, u = np.indices((h, w), dtype=np.float32)
    x, y = u + 0.5 - w / 2, v + 0.5 - h / 2
    r = np.hypot(x, y)
    angle = np.arctan2(y, x)
    coarse = noise(rng, r.shape, 67, 53)
    patina = noise(rng, r.shape, 16, 10)
    tooth = rng.standard_normal(r.shape).astype(np.float32)
    brush = noise(rng, r.shape, 52, 1.27)
    scratch = hairlines(rng, r.shape)
    wash = np.clip(0.58 + 0.24 * coarse + 0.19 * patina + 0.16 * tooth, 0, 1)
    shade = 1.18 * coarse + 0.88 * patina + 1.19 * tooth + 11 * scratch
    rough = 124 - 1.88 * coarse + 2.2 * patina + 3.6 * tooth - 28 * scratch
    metal = 180 + 2.4 * tooth + 17 * scratch
    height = 0.029 * tooth + 0.014 * patina - 0.098 * scratch
    # Make irregular pitch on turned faces without embossing a perfectly periodic pattern.
    rings = (np.sin(1.58 * r + 0.48 * np.sin(r * 0.21)) + np.sin(0.63 * r + 0.1 * patina)) * 0.65
    wipe = np.sin(0.06 * r + 3 * angle) * np.clip(r / 80, 0, 1)

    def band(value, center, width):
        return np.exp(-((value - center) / width) ** 2)

    if tile == SHELL:
        # A rolled highlight at the front, oxide in the shoulders and a subdued longitudinal wipe.
        fade = np.clip((-x - 126) / 165, 0, 1)
        edge = band(x, -290, 4) * wash
        step = band(x, -270, 12) + 0.65 * band(x, 192, 4.5)
        turned = noise(rng, r.shape, 1.6, 81)
        shade += 24 * edge - 5.7 * step + 1.6 * turned + 0.84 * brush
        rough += 6.3 * fade + 5 * turned - 33 * edge - 12
        metal += 7.8 * turned + 27 * edge - 27 * fade
        height += 0.017 * turned + 0.071 * edge
        rgb = np.array((59, 63, 68)) + fade[..., None] * (5, 0, -6)
    elif tile in {FACE, BUTTON}:
        radius = 175 if tile == FACE else 148
        edge = band(r, radius - 4, 2.8) + 0.64 * band(r, 101 if tile == FACE else 125, 2)
        seam = band(r, radius - 11, 1.45)
        shade += 2.46 * rings + 2.2 * wipe + 21 * edge * wash - 9 * seam
        rough -= 8 * rings + 6 * wipe + 31 * edge * wash + 13 - 7.5 * seam
        metal += 6 * rings + 23 * edge * wash + 14
        height += 0.03 * rings + 0.063 * edge - 0.09 * seam
        rgb = (69, 72, 76) if tile == FACE else (77, 79, 81)
    elif tile == BROAD:
        # Lower, wider lobe on the cast seat. The narrow collars catch a different light.
        skin = noise(rng, r.shape, 2.1, 2.1)
        shade += 1.65 * skin + 0.63 * brush + 6 * scratch
        rough += 5.8 * skin + 5 - 7 * scratch
        metal -= 33 - 33 * scratch
        height += 0.073 * skin + 0.015 * tooth
        rgb = (56, 60, 65)
    elif tile == PIN:
        rub = (band(y, -117, 8) + 0.6 * band(y, 123, 10)) * wash
        shade += 1.7 * brush + 13 * rub
        rough -= 15 + 6.3 * brush + 23 * rub
        metal += 15 + 24 * rub
        height += 0.019 * brush + 0.048 * rub
        rgb = (68, 71, 74)
    elif tile in {RECESS, INSIDE}:
        shade += 0.87 * rings if tile == INSIDE else 0.79 * brush
        rough += 27 - 2.7 * rings
        height *= 0.73
        metal -= 39
        rgb = (31, 33, 36) if tile == INSIDE else (46, 49, 54)
    elif tile in {ROLL, DISC}:
        # The casing is an unmarked, capped game prop. All changes are decorative.
        if tile == ROLL:
            roll = np.sin(2 * np.pi * y / 510)
            tarnish = np.clip(0.56 + 0.22 * coarse + 0.26 * roll + 0.15 * patina, 0, 1)
            hue = (0.83 * band(x, -299, 54) + 0.54 * band(x, 285, 29)) * tarnish
            polish = band(x, 334, 11) + 0.53 * band(x, -311, 5)
            finish = 0.8 * brush + 0.62 * noise(rng, r.shape, 122, 1.38)
            # Match the top and bottom of the cylindrical projection exactly before mip filtering.
            shade += 1.53 * coarse + 2.4 * patina + 9 * scratch
        else:
            hue = 0.31 * band(r, 88, 58) + 0.17 * wash
            polish = band(r, 131, 4.1) + 0.44 * band(r, 118, 2.3)
            finish = 1.3 * rings + 0.7 * wipe
            shade += 1.7 * brush - 8.4 * band(r, 123.5, 1.95)
        rgb = np.array((185, 143, 81)) - hue[..., None] * (24, 39, 20)
        shade += 3.67 * finish + 14 * polish
        rough += 6.5 * finish + 20 * hue - 15 * polish - 26
        metal += 29 - 23 * hue + 6 * finish
        height += 0.022 * finish + 0.051 * polish
        if tile == ROLL:
            ramp = np.linspace(0, 1, 110)[:, None]
            ramp = ramp * ramp * (3 - 2 * ramp)
            for plane in (rgb, shade, rough, metal, height):
                weight = ramp[:, :, None] if plane.ndim == 3 else ramp
                seam = plane[510:] * (1 - weight) + plane[:110] * weight
                plane[:110] = plane[510:] = seam
    else:
        assert tile in {LAMP, LIGHT}
        # The LED uses the same colour map for diffuse and emission. Keep highlights off the beam.
        if tile == LAMP:
            tint = (0.34 * np.exp(-(r / 107) ** 2) + 0.61 * np.exp(-(r / 55) ** 2)
                    + 0.084 * band(r, 95, 4.6) + 0.085 * band(r, 117, 2.4))
            fleck = band(np.hypot(x + 33, y + 38), 0, 24)
            red = 57 + 197 * np.sqrt(tint)
            rgb = np.stack((red, 11 + 36 * tint + 17 * fleck, 5 + 9 * tint + 5 * fleck), axis=-1)
            height = 0.011 * tooth - (r / 128) ** 2 * 4.2
            rough = 63 + 13 * (1 - tint) + 1.2 * tooth
        else:
            rgb = (220, 34, 6)
            height.fill(0)
            rough.fill(72)
        shade.fill(0)
        metal.fill(2)
    return layers(rgb, shade, rough, metal, height)


def make_maps(folder):
    maps = [np.full((SIZE[1], SIZE[0], 3), rgb, np.uint8)
            for rgb in ((45, 48, 51), (255, 137, 151), (128, 128, 255))]
    for i, tile in enumerate((SHELL, FACE, BROAD, BUTTON, RECESS, ROLL, DISC, LAMP, LIGHT, INSIDE, PIN)):
        x, y, w, h = tile
        for pixels, value in zip(maps, grain(tile, 2600 + i), strict=True):
            pixels[y:y+h, x:x+w] = np.clip(np.rint(value), 0, 255).astype(np.uint8)
    for name, pixels in zip(MAPS, maps, strict=True):
        if name != MAPS[2]:
            pixels = pixels.reshape(SIZE[1] // 2, 2, SIZE[0] // 2, 2, 3).mean(axis=(1, 3))
        write_png(folder / (name + ".png"), pixels)
