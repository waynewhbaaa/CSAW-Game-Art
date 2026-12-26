"""Check a downloaded release with the Python standard library. No network access."""
from __future__ import annotations
import base64
import hashlib
import json
import math
import struct
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
MODELS = ROOT / "models"


def require(value: bool, message: str) -> None:
    if not value:
        raise ValueError(message)


def fingerprint(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as file:
        for chunk in iter(lambda: file.read(1024 * 1024), b""):
            h.update(chunk)
    return h.hexdigest()


def verify_file_list() -> int:
    checked = set()
    for line in (ROOT / "SHA256SUMS.txt").read_text("utf-8").splitlines():
        sha, relative = line.split("  ", 1)
        f = (ROOT / relative).resolve()
        require(f.is_relative_to(ROOT) and f not in checked, "清单路径无效")
        require(fingerprint(f) == sha, "文件摘要不一致  " + relative)
        checked.add(f)
    require(len(checked) > 40, "清单条目不完整")
    return len(checked)


def verify_surface(data: dict, body: memoryview, modules: tuple[str, ...], finish: str,
                   names: tuple[str, ...], metallic: float = 1, roughness: float = 1,
                   tint: float | None = None, alpha: float = 1) -> None:
    matches = [(m["name"], p) for m in data["meshes"] for p in m["primitives"]
               if data["materials"][p["material"]]["name"] == finish]
    require(sorted(name for name, _ in matches) == sorted(modules), finish + " 材质分配错误")
    slots = {p["material"] for _, p in matches}
    require(len(slots) == 1, finish + " 存在多个同名材质")
    mat = data["materials"][slots.pop()]
    pbr = mat["pbrMetallicRoughness"]
    require(pbr.get("metallicFactor", 1) == metallic, finish + " 金属度错误")
    require(pbr.get("roughnessFactor", 1) == roughness, finish + " 粗糙度错误")
    if tint is not None:
        require(0 <= roughness <= 1 and 0 <= tint <= 1, finish + " 材质系数越界")
        require(pbr["baseColorFactor"] == [tint, tint, tint, alpha], finish + " 底色倍率或透明度错误")
        mode = "BLEND" if alpha < 1 else "OPAQUE"
        require(mat.get("alphaMode", "OPAQUE") == mode, finish + " 透明混合模式错误")
    for ref, expected in [(pbr["baseColorTexture"], names[0]),
                          (pbr["metallicRoughnessTexture"], names[1]),
                          (mat["normalTexture"], names[2])]:
        source = data["textures"][ref["index"]]["source"]
        require(data["images"][source]["name"] == expected, "贴图接线错误  " + expected)
    for module, primitive in matches:
        verify_streams(data, body, primitive, module + " " + finish)


def verify_streams(data: dict, body: memoryview, primitive: dict, finish: str) -> None:
    def unpack(index, fmt):
        acc = data["accessors"][index]
        block = data["bufferViews"][acc["bufferView"]]
        expected = (5123, "SCALAR") if fmt == "<H" else (5126, "VEC" + fmt[1])
        require((acc["componentType"], acc["type"]) == expected, finish + " 属性格式错误")
        start = block.get("byteOffset", 0)
        offset = start + acc.get("byteOffset", 0)
        size = struct.calcsize(fmt)
        end = offset + acc["count"] * size
        require(block.get("byteStride", size) == size, finish + " 属性步长错误")
        require(0 <= start <= offset < end <= start + block["byteLength"] <= len(body), finish + " 数据越界")
        return list(struct.iter_unpack(fmt, body[offset:end]))

    attr = primitive["attributes"]
    positions = unpack(attr["POSITION"], "<3f")
    count = len(positions)
    require(all(math.isfinite(c) for point in positions for c in point), finish + " 顶点坐标无效")
    uv = unpack(attr["TEXCOORD_0"], "<2f")
    normals = unpack(attr["NORMAL"], "<3f")
    tangents = unpack(attr["TANGENT"], "<4f")
    require(len(uv) == len(normals) == len(tangents) == count, finish + " 顶点属性数不一致")
    require(all(0 < u < 1 and 0 < v < 1 for u, v in uv), finish + " UV 越界")
    for n, t in zip(normals, tangents):
        require(abs(math.hypot(*n) - 1) < 1e-5, finish + " 法线长度错误")
        require(abs(math.hypot(*t[:3]) - 1) < 1e-5 and abs(t[3]) == 1, finish + " 切线长度或方向错误")
        require(abs(sum(a * b for a, b in zip(n, t[:3]))) < 1e-5, finish + " 切线与法线不垂直")
    indices = unpack(primitive["indices"], "<H")
    require(len(indices) % 3 == 0 and all(i[0] < count for i in indices), finish + " 索引无效")
    for i in range(0, len(indices), 3):
        a, b, c = (item[0] for item in indices[i:i + 3])
        require(tangents[a][3] == tangents[b][3] == tangents[c][3], "同一三角面切线方向不一致")
        (u, v), (s, t), (x, y) = uv[a], uv[b], uv[c]
        area = (s - u) * (y - v) - (x - u) * (t - v)
        require(area * tangents[a][3] < 0, finish + " UV 退化或切线方向错误")
        p, q, r = positions[a], positions[b], positions[c]
        dx, dy, dz = (q[j] - p[j] for j in range(3))
        ex, ey, ez = (r[j] - p[j] for j in range(3))
        cross = (dy * ez - dz * ey, dz * ex - dx * ez, dx * ey - dy * ex)
        require(math.hypot(*cross) > 0, finish + " 存在零面积三角面")


def verify_compact(data: dict, body: memoryview) -> None:
    """Every split corner of the pre-existing stock shape key needs the right displacement."""
    stock, = [m for m in data["meshes"] if m["name"] == "07_Stock"]
    require(stock["extras"]["targetNames"] == ["CTR Compact"] and stock["weights"] == [0],
            "枪托形态键或默认值错误")
    zones = {}
    for p in stock["primitives"]:
        zone = p["extras"]["artZone"]
        target, = p["targets"]
        acc = data["accessors"][target["POSITION"]]
        count = data["accessors"][p["attributes"]["POSITION"]]["count"]
        require(acc["count"] == count and acc["type"] == "VEC3" and acc["componentType"] == 5126,
                "枪托形态键和顶点不匹配")
        view = data["bufferViews"][acc["bufferView"]]
        start = view.get("byteOffset", 0)
        end = start + view["byteLength"]
        require(not acc.get("byteOffset") and view.get("byteStride", 12) == 12 and
                0 <= start < end <= len(body) and end - start == count * 12, "形态键数据范围错误")
        delta = struct.unpack_from("<3f", body, start)
        require(list(delta) == acc["min"] == acc["max"] and zones.setdefault(zone, delta) == delta and
                body[start:end] == bytes(body[start:start + 12]) * count, "形态键分区位移不一致")
    require(set(zones) == {"neck", "swing", "sleeve"} and zones["neck"] == zones["swing"] == (0, 0, 0)
            and zones["sleeve"][0] < 0 and zones["sleeve"][1:] == (0, 0), "枪托姿态分区错误")


def verify_ensemble(data: dict, body: memoryview) -> None:
    """Check V26-only materials, the emissive texture and the normalized colour streams."""
    detail = ("DetailColor", "DetailFinish", "DetailNormal")
    for module, part, tint, rough, metal in (
            ("08_Muzzle", "Tip / shell", 0.87, 1, 0.94),
            ("08_Muzzle", "Tip / shadow rings", 0.43, 1, 0.74),
            ("08_Muzzle", "Tip / rim and stem", 1, 0.89, 1),
            ("08_Muzzle", "Tip / inset", 0.49, 1, 0.5),
            ("08_Muzzle", "Tip / collar", 0.69, 0.86, 1),
            ("14_Folding hinge", "Hinge / enamel", 0.42, 1, 0.67),
            ("14_Folding hinge", "Hinge / inner rim", 0.25, 1, 0.57),
            ("14_Folding hinge", "Hinge / black spindle", 0.61, 0.91, 1),
            ("14_Folding hinge", "Hinge / graphite", 0.96, 0.96, 1),
            ("14_Folding hinge", "Hinge / frosted shoulder", 0.77, 1, 0.91),
            ("14_Folding hinge", "Hinge / soft wells", 0.32, 1, 0.39),
            ("14_Folding hinge", "Hinge / medallion", 0.93, 0.84, 1),
            ("18_PEQ status", "Status / red glass", 1, 1, 1),
            ("21_Ejected prop", "Prop / worn brass", 1, 1, 1),
            ("21_Ejected prop", "Prop / dark end", 0.064, 1, 0.83)):
        verify_surface(data, body, (module,), "26 • " + part, detail, metal, rough, tint)
    total = 0
    letters = 0
    used = set()
    for mesh in data["meshes"]:
        textured = False
        for p in mesh["primitives"]:
            used.add(p["material"])
            mat = data["materials"][p["material"]]
            attr = p["attributes"]
            textured |= "normalTexture" in mat
            if mesh["name"] == "18_PEQ status":
                require(mat["emissiveTexture"] == mat["pbrMetallicRoughness"]["baseColorTexture"] and
                        mat["emissiveFactor"] == [1, 1, 1] and
                        mat["extensions"]["KHR_materials_emissive_strength"]["emissiveStrength"] == 3.2,
                        "指示灯发光贴图或强度错误")
            if mat["name"] == "26 • Grip / charcoal print":
                require(mesh["name"] == "05_Grip" and "COLOR_0" not in attr, "握把字面分配错误")
                letters += data["accessors"][p["indices"]]["count"]
            if "COLOR_0" not in attr:
                continue
            require(mat.get("alphaMode", "OPAQUE") == "OPAQUE" and "emissiveFactor" not in mat,
                    "透明或发光部件误用了接缝着色")
            acc = data["accessors"][attr["COLOR_0"]]
            view = data["bufferViews"][acc["bufferView"]]
            require(acc["componentType"] == 5121 and acc["type"] == "VEC4" and acc.get("normalized") is True
                    and not acc.get("byteOffset") and acc["count"] == data["accessors"][attr["POSITION"]]["count"],
                    "接缝着色数据格式错误")
            start = view.get("byteOffset", 0)
            end = start + view["byteLength"]
            require(0 <= start < end <= len(body) and start % 4 == 0 and view.get("byteStride", 4) == 4
                    and view["byteLength"] == 4 * acc["count"] and min(body[start+3:end:4]) == 255,
                    "接缝着色数据长度或透明度错误")
            total += 1
        require(textured, mesh["name"] + " 缺少表面贴图")
    require(letters == 410 * 3, "握把字形缺少笔画")
    require(total == 193 and len(used) == len(data["materials"]) == 164, "材质或接缝着色分组错误")


def verify_playback(data: dict, body: memoryview) -> None:
    """Validate the module pivots and sampled tracks used by the V27 viewer."""
    nodes = data["nodes"]
    roots = data["scenes"][data.get("scene", 0)]["nodes"]
    require(len(roots) == 1 and len(data["animations"]) == 1, "查看器需要一个整模和一条动画")
    root = roots[0]
    pivots = [root] + nodes[root]["children"]
    groups = {i: nodes[i]["extras"]["moduleIndex"] for i in pivots}
    require(len(pivots) == 23 and groups[root] == 0 and set(groups.values()) == set(range(23))
            and all(nodes[i]["extras"]["label"] for i in pivots), "部件编号或名称不完整")
    expected = {(i, "translation") for i in (0, 4, 11, 17, 20, 21)}
    expected.update((i, "rotation") for i in (0, 4, 7, 12, 13, 19, 21, 22))
    expected.update(((18, "scale"), (21, "scale")))
    clip = data["animations"][0]
    times = struct.pack("<552f", *(frame / 24 for frame in range(552)))
    for channel in clip["channels"]:
        target = channel["target"]
        key = groups.get(target["node"]), target["path"]
        require(key in expected, "重复或未知的动画目标")
        expected.remove(key)
        track = clip["samplers"][channel["sampler"]]
        method = "STEP" if key[1] == "scale" else "LINEAR"
        require(track.get("interpolation", "LINEAR") == method, "动画插值方式错误")
        for attr, width in (("input", 1), ("output", 4 if key[1] == "rotation" else 3)):
            acc = data["accessors"][track[attr]]
            block = data["bufferViews"][acc["bufferView"]]
            start = block.get("byteOffset", 0) + acc.get("byteOffset", 0)
            end = start + width * len(times)
            require(acc["componentType"] == 5126 and acc["count"] == 552
                    and acc["type"] == {1: "SCALAR", 3: "VEC3", 4: "VEC4"}[width]
                    and block.get("byteStride", 4 * width) == 4 * width
                    and 0 <= block.get("byteOffset", 0) <= start < end
                    <= block.get("byteOffset", 0) + block["byteLength"] <= len(body), "动画帧格式或长度错误")
            if attr == "input":
                require(body[start:end] == times, "动画时间轴与工程帧号不一致")
    require(not expected, "缺少查看器动画轨道")


def verify_model(path: Path) -> int:
    buf = path.read_bytes()
    tag, version, size, header_size, chunk = struct.unpack_from("<4sIII4s", buf)
    require((tag, version, size, chunk) == (b"glTF", 2, len(buf), b"JSON"), path.name)
    data = json.loads(buf[20:20+header_size])
    body_len, chunk = struct.unpack_from("<I4s", buf, 20+header_size)
    body = memoryview(buf)[28+header_size:]
    require(chunk == b"BIN\0" and len(body) == body_len, "无效的二进制区")
    require(not any("uri" in r for r in data["buffers"]), "发现外部缓冲区")
    counts = 0
    mapped = set()
    for mesh in data["meshes"]:
        for primitive in mesh["primitives"]:
            counts += data["accessors"][primitive["indices"]]["count"] // 3
            mat = data["materials"][primitive["material"]]
            if mat.get("normalTexture"):
                mapped.add(mat["name"])
                needed = {"POSITION", "NORMAL", "TEXCOORD_0", "TANGENT"}
                require(needed.issubset(primitive["attributes"]), "缺少 UV 或切线")
    if "_Cover" not in path.name:
        require(len(data["meshes"]) == 22 and data.get("animations"), "模块或动画缺失")
    if path.name.startswith(tuple(f"CSAW_{i}" for i in range(13, 27))):
        revision = int(path.name[5:7])
        names = {"Graphite", "Satin", "Peen"}
        if revision >= 14:
            grip = ("GripColor", "GripRoughness", "GripNormal")
            names.update(grip)
            verify_surface(data, body, ("05_Grip",), "14 • Grip / molded stipple", grip, metallic=0)
        if revision >= 15:
            sand = ("SandColor", "SandFinish", "SandNormal")
            names.update(sand)
            verify_surface(data, body, ("10_PEQ box",), "15 • PEQ / sand finish", sand)
        if revision >= 16:
            carbon = ("CarbonColor", "CarbonFinish", "CarbonNormal")
            names.update(carbon)
            modules = ("02_Upper receiver", "03_Lower receiver", "06_Handguard")
            verify_surface(data, body, modules, "16 • Black / satin graphite", carbon)
            verify_surface(data, body, modules, "16 • Black / cool trim", carbon, roughness=0.91)
        if revision >= 17:
            patina = ("PatinaColor", "PatinaFinish", "PatinaNormal")
            names.update(patina)
            for module, part, tint, rough in (
                    ("04_Magazine", "Magazine / pressed oxide", 1, 1),
                    ("04_Magazine", "Magazine / satin seams", 0.94, 0.88),
                    ("04_Magazine", "Magazine / dark base", 1, 1),
                    ("04_Magazine", "Magazine / rolled lip", 0.97, 0.86),
                    ("07_Stock", "CTR / molded shell", 1, 0.91),
                    ("07_Stock", "CTR / textured web", 0.82, 0.96),
                    ("07_Stock", "CTR / rubber heel", 1, 0.91),
                    ("07_Stock", "CTR / inset rubber", 0.62, 0.99)):
                verify_surface(data, body, (module,), "17 • " + part, patina, roughness=rough, tint=tint)
            verify_compact(data, body)
        if revision >= 18:
            coat = ("CoatColor", "CoatFinish", "CoatNormal")
            names.update(coat)
            for part, tint, rough, metal in (
                    ("R4 / graphite", 0.86, 1, 0.83), ("R4 / charcoal trim", 0.75, 0.96, 0.88),
                    ("R4 / milled edge", 1, 0.82, 1), ("R4 / dark flint", 0.49, 0.92, 0.92),
                    ("R4 / shade", 0.29, 1, 0.47), ("R4 / elastomer", 0.51, 1, 0),
                    ("R4 / raised keys", 0.86, 1, 0.05), ("R4 / coated glass", 1, 1, 1),
                    ("RC2 / fine ceramic", 1, 1, 1), ("RC2 / satin edge", 1, 0.89, 1),
                    ("RC2 / charcoal face", 0.62, 1, 0.83), ("RC2 / dark seam", 0.44, 0.93, 0.93),
                    ("RC2 / smoked band", 0.69, 0.97, 0.89), ("RC2 / shadow", 0.23, 1, 1)):
                module = "01_Red dot" if part.startswith("R4") else "09_SureFire RC2"
                alpha = 0.285 if part == "R4 / coated glass" else 1
                verify_surface(data, body, (module,), "18 • " + part, coat, metal, rough, tint, alpha)
            optic, = (m for m in data["meshes"] if m["name"] == "01_Red dot")
            dot, = (data["materials"][p["material"]] for p in optic["primitives"]
                    if data["materials"][p["material"]]["name"] == "23 • Reflex point")
            require(dot["emissiveFactor"][0] == 1 and
                    dot["extensions"]["KHR_materials_emissive_strength"]["emissiveStrength"] == 1.75,
                    "红点材质错误")
        if revision >= 19:
            touch = ("TouchColor", "TouchFinish", "TouchNormal")
            names.update(touch)
            for module, part, tint, rough, metal in (
                    ("15_Angled foregrip", "AFG / pebbled frame", 1, 1, 0),
                    ("15_Angled foregrip", "AFG / molded trim", 0.80, 0.95, 0),
                    ("15_Angled foregrip", "AFG / inset", 0.56, 1, 0),
                    ("15_Angled foregrip", "AFG / traction ribs", 0.91, 0.94, 0),
                    ("15_Angled foregrip", "AFG / fine strakes", 0.64, 0.84, 0),
                    ("16_Remote lead", "Lead / smooth jacket", 0.82, 1, 0),
                    ("16_Remote lead", "Lead / rubber boots", 0.65, 1, 0),
                    ("16_Remote lead", "Remote / formed rim", 0.93, 0.92, 0.08),
                    ("16_Remote lead", "Remote / dark case", 0.58, 0.98, 0.18),
                    ("16_Remote lead", "Remote / satin trim", 0.98, 0.78, 0.78),
                    ("17_Pressure switch", "Pad / soft field", 0.84, 1, 0),
                    ("17_Pressure switch", "Pad / raised rubber", 1, 0.94, 0)):
                verify_surface(data, body, (module,), "19 • " + part, touch, metal, rough, tint)
        if revision >= 20:
            slate = ("SlateColor", "SlateFinish", "SlateNormal")
            names.update(slate)
            for module, part, tint, rough, metal in (
                    ("19_Trigger", "Trigger / burnished curve", 1, 1, 1),
                    ("11_Charging handle", "Handle / brushed spine", 0.86, 0.95, 0.92),
                    ("11_Charging handle", "Handle / charcoal wings", 1, 1, 0.92),
                    ("11_Charging handle", "Handle / smoked bridge", 1, 0.93, 1),
                    ("11_Charging handle", "Handle / dark lip", 0.54, 1, 0.65),
                    ("11_Charging handle", "Handle / satin ridges", 0.92, 0.93, 1)):
                verify_surface(data, body, (module,), "20 • " + part, slate, metal, rough, tint)
        if revision >= 21:
            relief = ("ReliefColor", "ReliefFinish", "ReliefNormal")
            names.update(relief)
            for module, part, tint, rough, metal in (
                    ("22_Selector", "Selector / charcoal body", 0.90, 1, 0.95),
                    ("22_Selector", "Selector / dark rings", 0.86, 0.95, 1),
                    ("22_Selector", "Selector / inset", 1, 1, 0.96),
                    ("22_Selector", "Selector / brushed ribs", 1, 0.94, 1),
                    ("22_Selector", "Selector / ivory dash", 1, 1, 0),
                    ("12_Bolt catch", "Paddle / rolled rim", 0.92, 1, 0.96),
                    ("12_Bolt catch", "Paddle / graphite field", 0.88, 1, 0.88),
                    ("12_Bolt catch", "Paddle / smoked strip", 1, 0.93, 1),
                    ("12_Bolt catch", "Paddle / satin bars", 1, 0.95, 1)):
                verify_surface(data, body, (module,), "21 • " + part, relief, metal, rough, tint)
        if revision >= 22:
            contour = ("ContourColor", "ContourFinish", "ContourNormal")
            names.update(contour)
            verify_surface(data, body, ("03_Lower receiver",), "22 • Contour / release and guard", contour)
        if revision >= 23:
            stamp = ("StampColor", "StampFinish", "StampNormal")
            names.update(stamp)
            for part, tint, rough, metal in (
                    ("Emblem / brushed graphite", 1, 1, 1),
                    ("Legend / satin letters", 1, 1, 1),
                    ("Pins / turned caps", 1, 1, 1),
                    ("Pins / dark seats", 1, 1, 1),
                    ("Mark / circle", 0.71, 0.95, 0.83),
                    ("Mark / single stroke", 1, 1, 0.31),
                    ("Mark / paired groups", 0.56, 0.91, 0.94)):
                verify_surface(data, body, ("03_Lower receiver",), "23 • " + part, stamp, metal, rough, tint)
        if revision >= 24:
            window = ("WindowColor", "WindowFinish", "WindowNormal")
            names.update(window)
            upper, lid, port = "02_Upper receiver", "13_Dust cover", "20_Port highlight"
            for module, part, tint, rough, metal in (
                    (upper, "Window / rolled border", 1, 0.96, 1),
                    (upper, "Window / recess", 0.36, 1, 0.52),
                    (upper, "Hinge / long rolls", 0.66, 1, 0.94),
                    (upper, "Hinge / split rings", 0.38, 1, 0.92),
                    (upper, "Hinge / end caps", 0.62, 1, 1),
                    (upper, "Hinge / dark core", 0.71, 1, 0.96),
                    (lid, "Liner / raised rim", 0.84, 0.95, 1),
                    (lid, "Liner / return", 0.36, 1, 0.85),
                    (lid, "Liner / transition", 0.73, 1, 0.86),
                    (lid, "Liner / recessed panels", 0.474, 1, 0.775),
                    (lid, "Liner / curved centre", 0.435, 1, 0.96),
                    (lid, "Liner / rolled trim", 0.7, 0.97, 1),
                    (lid, "Liner / shadow", 0.152, 1, 0.86),
                    (port, "Port / brushed field", 0.72, 1, 1),
                    (port, "Port / satin facet", 0.91, 1, 1),
                    (port, "Port / letter panel", 0.91, 1, 0.93),
                    (port, "Port / shoulder", 0.77, 0.99, 1),
                    (port, "Port / interrupted shadow", 0.725, 1, 1),
                    (port, "Port / flute", 0.735, 1, 1),
                    (port, "Port / round lip", 1, 0.8, 1),
                    (port, "Port / dark roll", 0.7, 1, 0.98),
                    (port, "Port / centre shade", 0.26, 1, 0.7),
                    (port, "Port / glint", 1, 0.85, 0.89)):
                verify_surface(data, body, (module,), "24 • " + part, window, metal, rough, tint)
        if revision >= 25:
            assist = ("AssistColor", "AssistFinish", "AssistNormal")
            names.update(assist)
            for part, tint, rough, metal in (
                    ("Assist / backing", 0.84, 1, 0.92),
                    ("Assist / reveal", 0.53, 1, 0.72),
                    ("Assist / fairing", 0.82, 1, 1),
                    ("Assist / recessed collar", 0.37, 1, 0.9),
                    ("Assist / satin rims", 0.88, 0.93, 1),
                    ("Assist / sleeve", 0.85, 1, 1),
                    ("Assist / spot rim", 0.92, 0.93, 1),
                    ("Assist / dark spot", 0.37, 1, 0.91),
                    ("Assist / turned face", 0.78, 1, 1),
                    ("Assist / grooves", 0.39, 1, 0.94),
                    ("Assist / centre", 0.74, 1, 0.96),
                    ("Deflector / graphite", 0.86, 1, 0.93)):
                verify_surface(data, body, ("02_Upper receiver",), "25 • " + part, assist, metal, rough, tint)
        if revision >= 26:
            names.update(("DetailColor", "DetailFinish", "DetailNormal"))
            verify_ensemble(data, body)
            verify_playback(data, body)
        expected_mapped = {13: 4, 14: 5, 15: 6, 16: 8, 17: 16, 18: 30, 19: 42, 20: 48, 21: 57, 22: 58,
                           23: 65, 24: 88, 25: 100, 26: 115}
        require(len(mapped) == expected_mapped[revision], "贴图材质数量错误")
        require(len(data["images"]) == len(names) and {im["name"] for im in data["images"]} == names,
                "贴图数量或名称错误")
        for im in data["images"]:
            name = im["name"]
            block = data["bufferViews"][im["bufferView"]]
            a = block.get("byteOffset", 0)
            raw = body[a:a+block["byteLength"]]
            if name.startswith(("Slate", "Relief", "Contour", "Stamp")):
                dimensions = (1024, 1024) if name.endswith("Normal") else (512, 512)
                require(struct.unpack_from(">II", raw, 16) == dimensions, name + " 贴图分辨率错误")
            if name.startswith(("Window", "Assist", "Detail")):
                dimensions = (2048, 1024) if name.endswith("Normal") else (1024, 512)
                require(struct.unpack_from(">II", raw, 16) == dimensions, name + " 贴图分辨率错误")
            folder = MODELS / "surface"
            if revision >= 26 and not name.startswith("Detail") and not name.endswith(("Normal", "Peen")):
                folder /= "26"
            require(raw == (folder / (name + ".png")).read_bytes(), "内嵌贴图不匹配  " + name)
    return counts


def main() -> None:
    count = verify_file_list()
    print(f"文件摘要    {count} 项通过")
    expected = {"CSAW_13.glb": 917692, "CSAW_13_Lite.glb": 454474, "CSAW_13_Cover.glb": 35152,
                "CSAW_14.glb": 917692, "CSAW_14_Lite.glb": 454474,
                "CSAW_15.glb": 917444, "CSAW_15_Lite.glb": 454542,
                "CSAW_16.glb": 894239, "CSAW_16_Lite.glb": 435985,
                "CSAW_17.glb": 874670, "CSAW_17_Lite.glb": 435767,
                "CSAW_18.glb": 791856, "CSAW_18_Lite.glb": 431973,
                "CSAW_19.glb": 785530, "CSAW_19_Lite.glb": 431971,
                "CSAW_20.glb": 785038, "CSAW_20_Lite.glb": 431957,
                "CSAW_21.glb": 784574, "CSAW_21_Lite.glb": 431845,
                "CSAW_22.glb": 784454, "CSAW_22_Lite.glb": 430103,
                "CSAW_23.glb": 781862, "CSAW_23_Lite.glb": 414575,
                "CSAW_24.glb": 778430, "CSAW_24_Lite.glb": 387577,
                "CSAW_25.glb": 779418, "CSAW_25_Lite.glb": 376669,
                "CSAW_26.glb": 757873, "CSAW_26_Lite.glb": 374761}
    require(all((MODELS / name).is_file() for name in expected), "缺少发布模型")
    for f in sorted(MODELS.glob("*.glb")):
        n = verify_model(f)
        require(n == expected.get(f.name, n), "三角面数量与记录不一致")
        print(f"{f.name}    {n:,} 个三角面")
    page = (ROOT / "viewer" / "compare.html").read_text("utf-8")
    for n in ("12", "13"):
        raw = (MODELS / f"CSAW_{n}_Cover.glb").read_bytes()
        require(base64.b64encode(raw).decode() in page, "扫光页与模型不一致")
    print("12/13 版扫光页、14 版握把、15 版沙色外壳、16 版黑色机匣和护木、17 版枪托和弹匣、"
          "18 版瞄准镜和消音器、19 版前握把和鼠尾开关、20 版扳机和拉机柄、21 版快慢机和挂机释放片、"
          "22 版弹匣释放钮和扳机护圈、23 版机匣铭文和销钉、24 版抛壳口和防尘盖、"
          "25 版复进助推器和抛壳挡块、26 版全 22 组材质、形态键及内嵌贴图、"
          "27 版查看器所用两档模型的 16 条动画轨道通过校验")


if __name__ == "__main__":
    try:
        main()
    except (OSError, ValueError, KeyError, IndexError, struct.error) as err:
        sys.exit(f"检查失败    {err}")
