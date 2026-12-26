"""V26 palette. Rebalance existing colour and roughness together, retaining the original normal maps."""
from pathlib import Path

import bpy
import numpy as np

from artwork import write_png

# Midtone in sRGB, channel bias, contrast, roughness shift, highlight separation and metal boost.
# These are local transforms of the underlying masks so a wrap stays continuous across its UV seam.
FINISH = {
    "Graphite": (235, (-3, -2, -1), 1.10, -8, 1.09, 0),
    "Grip": (40, (-1, 0, 0), 1.26, 7, 1.27, 0),
    "Sand": (115, (6, 2, -2), 1.08, 4, 1.16, 3),
    "Carbon": (61, (-4, -3, -2), 1.26, -7, 1.32, 9),
    "Patina": (46, (-1, -1, -2), 1.12, 2, 1.18, 5),
    "Coat": (44, (-1, 0, 1), 1.18, -9, 1.23, 9),
    "Touch": (39, (1, 1, 0), 1.21, 6, 1.22, 0),
    "Slate": (48, (1, 2, 3), 1.21, -10, 1.29, 10),
    "Relief": (53, (0, 1, 2), 1.19, -7, 1.19, 8),
    "Contour": (50, (-2, -1, 0), 1.24, -5, 1.23, 6),
    "Stamp": (72, (1, 1, 0), 1.08, -5, 1.16, 5),
    "Window": (61, (-3, -2, -2), 1.14, -6, 1.11, 5),
    "Assist": (61, (-1, 0, 1), 1.12, -5, 1.17, 5),
}


def pair(group):
    if group == "Graphite":
        return "Graphite", "Satin"
    return group + "Color", group + ("Roughness" if group == "Grip" else "Finish")


REPAINT = {name for key in FINISH for name in pair(key)}


def pixels(path):
    # Read the original PNG as data, with no display transform or change to the live material.
    image = bpy.data.images.load(str(path), check_existing=False)
    try:
        image.colorspace_settings.name = "Non-Color"
        w, h = image.size
        values = np.empty((h, w, 4), dtype=np.float32)
        image.pixels.foreach_get(values.ravel())
        return np.rint(values[::-1, :, :3] * 255)
    finally:
        bpy.data.images.remove(image)


def accents(group, rgb, rough, metal, rub):
    """Follow the original islands, using their polished ridges as the wear mask."""
    y, x = np.indices(rough.shape, dtype=np.float32) * 2 + 1
    burnish = np.clip(0.4 + 0.63 * rub, 0, 1)

    def detail(mask, lift, gloss, alloy=0):
        rgb[:] += (mask * lift)[..., None]
        rough[:] -= mask * gloss
        metal[:] += mask * alloy

    if group == "Patina":
        # Side ribs run into the magazine lip. Leave a rougher border around the heel pad.
        rib = (x >= 1040) & (y < 824)
        detail(rib * burnish * (0.45 + 0.55 * np.exp(-((y - 655) / 92)**2)), 7, 14, 6)
        detail(((x < 1040) & (y < 1814)) * burnish ** 2, 5, 12)
        detail(((1040 <= x) & (x < 1600) & (824 <= y)) * (1 - burnish), -2, -7)
    elif group == "Coat":
        # A cool ceramic tube with a warmer wiped band at the end. No change to the glass islands.
        shell = (x < 1152) & (y < 1024)
        edge = np.exp(-((x - 88) / 72)**2) * shell
        rgb[:] += edge[..., None] * (3, 0, -3)
        detail(shell * burnish, 3.7, 8, 3)
        dial = np.hypot(x - 1248, y - 1504)
        detail(np.exp(-((dial - 115) / 6.2)**2) * burnish, 11, 17, 6)
    elif group == "Carbon":
        guard = (x >= 1496) | (y >= 1452)
        detail(guard * burnish ** 2, 6, 9, 3)
        detail((~guard) * np.clip((metal - 165) / 37, 0, 1), 4.6, 11, 5)
    elif group == "Touch":
        field = (1408 <= x) & (320 <= y) & (y < 640)
        # Soft polish across the rib tops, and a narrow grain following the flexible lead.
        rub_pad = np.exp(-((x - 1730) / 204)**4 - ((y - 480) / 92)**4)
        detail(field * rub_pad * np.clip((196 - rough) / 37, 0, 1), 7.5, 19)
        detail(field * (1 - burnish), -2.3, -4)
        seam = (y - 1832) % 192
        detail((y >= 1808) * np.exp(-((seam - 106) / 3.5)**2), 5, 17)
        detail(((x < 1408) & (y < 1280)) * burnish ** 2, 4.7, 13)
    elif group == "Slate":
        # Brighten the rolled blade edge independently of the shoulder of the handle.
        flat = (x < 432) & (y < 352)
        detail(flat * np.clip((metal - 146) / 62, 0, 1), 7, 5)
        strip = (y >= 888) * np.exp(-((((x - 32) % 960) - 268) / 144)**4)
        detail(strip * (0.39 + 0.61 * burnish), 9, 12, 3)
        detail(((528 <= x) & (352 <= y) & (y < 488)) * burnish, 5, 8, 5)
    elif group == "Relief":
        # The rims of the horizontal and vertical ribs use separate areas of the atlas.
        ribs = ((x < 736) & (348 <= y) & (y < 524)) | ((564 <= x) & (x < 896) & (524 <= y) & (y < 848))
        detail(ribs * burnish, 8.5, 13, 7)
        detail(((x < 564) & (524 <= y) & (y < 848)) * burnish, 4, 8)
    elif group == "Contour":
        detail(((210 <= x) & (x < 430) & (264 <= y) & (y < 650)) * burnish, 7.5, 14, 4)
        detail((y < 264) * burnish ** 2, 4, 9, 4)
    elif group == "Stamp":
        detail(np.clip((metal - 171) / 47, 0, 1) * burnish, 4, 12)
    elif group in {"Window", "Assist"}:
        detail(np.clip((metal - 183) / 42, 0, 1) * burnish, 4.4, 8)


def adjust(group, rgb, finish):
    mid, bias, contrast, shift, separation, boost = FINISH[group]
    tone = rgb.mean(axis=2)
    rough, metal = finish[:, :, 1], finish[:, :, 2]
    active = np.ones_like(tone)
    if group == "Coat":
        active *= np.clip((rough - 52) / 28, 0, 1)  # keep the optic tint
    if group in {"Sand", "Relief", "Stamp"}:
        active *= np.clip((200 - tone) / 80, 0.2, 1)  # protect the ink
    if group == "Sand":
        active *= np.clip((tone - 50) / 40, 0.16, 1)
    shoulder = np.clip((tone - mid) / max(10, 0.27 * mid), -1, 1)
    polish = np.clip((np.median(rough) - rough) / 24, -1, 1)
    rub = 0.64 * shoulder + 0.36 * polish
    change = np.clip((tone - mid) * (contrast - 1), -5, 7) + 2.0 * rub
    rgb += active[..., None] * (np.array(bias) + change[..., None])
    diff = np.clip((rough - np.median(rough)) * (separation - 1), -10, 10)
    rough += active * (shift + diff - 6 * rub)
    # Leave unplated and constant masks intact, including the V13 and V14 scalar finishes.
    if boost:
        metal += active * np.clip((metal - 35) / 70, 0, 1) * (boost + 6 * rub)
    accents(group, rgb, rough, metal, rub)
    return rgb, finish


def repaint(source, folder):
    folder.mkdir(exist_ok=True)
    images = {Path(im.filepath[2:]).stem: im for im in bpy.data.images if im.packed_file}
    for family in FINISH:
        names = pair(family)
        adjusted = adjust(family, *(pixels(source / (name + ".png")) for name in names))
        for name, value in zip(names, adjusted, strict=True):
            path = folder / (name + ".png")
            write_png(path, value)
            old = images[name]
            im = bpy.data.images.load(str(path))
            im.name = "26 / " + name
            im.colorspace_settings.name = old.colorspace_settings.name
            im.pack()
            im.filepath = im.packed_files[0].filepath = "//surface/26/" + path.name
            old.user_remap(im)
            bpy.data.images.remove(old)


def update_images(data, blocks, folder):
    for im in data["images"]:
        if im["name"] in REPAINT:
            blocks[im["bufferView"]] = (folder / (im["name"] + ".png")).read_bytes()


# Scalar trims have no atlas. Preserve the original procedural noise and printed type.
# The RGB multipliers are linear. The last number offsets the whole roughness range.
PROFILES = (
    ((0.92, 0.96, 0.99), -0.033, ("Parkerized steel", "Smoked aluminium", "Forging / bead blast",
                                  "R4 / machined lip", "Charcoal / return", "Soft graphite / crest")),
    ((0.92, 0.98, 1.08), -0.022, ("Blued graphite / neck", "Blued sockets", "Bolt black", "Carbon black",
                                  "Panel / dark enamel", "Satin graphite / saddle")),
    ((1.13, 1.1, 1.06), -0.041, ("Titanium", "Burnished edge", "Satin nickel / bridge", "Insignia / cut edge",
                                 "Insignia / glint", "R4 / copper edge")),
    ((0.79, 0.83, 0.86), 0.037, ("Recess", "Insignia / shade", "Insignia / dark outline", "Velvet / inset field",
                                 "Panel / shadow margin", "Port / dark oxide")),
    ((0.97, 0.96, 0.92), 0.052, ("Elastomer", "Rubberised trim", "Graphite anti-slip")),
    ((1.01, 1.015, 0.97), 0.032, ("Stock / polymer", "Pebbled nylon", "Frosted charcoal / collar")),
    ((1.055, 1.015, 0.952), 0.024, ("PEQ / field tan", "PEQ / raised panels", "PEQ / edge")),
    ((1.13, 1.02, 0.91), -0.034, ("Worn brass", "PEQ / smoked garnet")),
    ((1.04, 1.04, 1.025), -0.024, ("Signal", "Indicator")),
    ((1.15, 1.14, 1.12), -0.026, ("Etch", "Laser etch / cool grey", "R4 / ghost ink", "R4 / printed ash",
                                  "RC2 / etched grey", "AFG / printed grey", "Handle / grey marking")),
    ((0.98, 0.968, 0.942), 0.023, ("Screen ink", "R4 / warm ink")),
)
TRIM = {key: (np.array(tint), delta) for tint, delta, keys in PROFILES for key in keys}


def trims():
    seen = set()
    for mat in bpy.data.materials:
        key = mat.name.partition(" • ")[2]
        if key not in TRIM:
            continue
        seen.add(key)
        tint, shift = TRIM[key]
        shader = next(node for node in mat.node_tree.nodes if node.type == "BSDF_PRINCIPLED")
        base = shader.inputs["Base Color"]
        if base.is_linked:
            ramp = base.links[0].from_node
            assert ramp.type == "VALTORGB"
            for stop in ramp.color_ramp.elements:
                stop.color[:3] = np.minimum(1, np.array(stop.color[:3]) * tint)
        else:
            base.default_value[:3] = np.minimum(1, np.array(base.default_value[:3]) * tint)
        mat.diffuse_color[:3] = np.minimum(1, np.array(mat.diffuse_color[:3]) * tint)
        rough = shader.inputs["Roughness"]
        rough.default_value += shift
        if rough.is_linked:
            mapping = rough.links[0].from_node
            assert mapping.type == "MAP_RANGE"
            for name in ("To Min", "To Max"):
                mapping.inputs[name].default_value += shift
    assert seen == TRIM.keys(), TRIM.keys() - seen


def trim_factors(data):
    seen = set()
    for mat in data["materials"]:
        key = mat["name"].partition(" • ")[2]
        if key in TRIM:
            tint, shift = TRIM[key]
            pbr = mat["pbrMetallicRoughness"]
            assert "baseColorTexture" not in pbr
            rgb = pbr["baseColorFactor"]
            rgb[:3] = np.minimum(1, np.array(rgb[:3]) * tint).tolist()
            pbr["roughnessFactor"] += shift
            seen.add(key)
    assert seen == TRIM.keys(), TRIM.keys() - seen
