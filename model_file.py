# SPDX-FileCopyrightText: 2026 ACGGIT
# SPDX-FileCopyrightText: 2026 sunkanwei
# SPDX-License-Identifier: GPL-3.0-only
"""Read embedded glTF geometry and build small local catalog images without opening a scene."""

import json
import math
import mmap
from pathlib import Path
import struct
import zlib


def edit_image_size(path):
    """Read PNG or JPEG dimensions before a paid image-edit request."""
    with Path(path).open("rb") as stream:
        header = stream.read(24)
        if (
            header.startswith(b"\x89PNG\r\n\x1a\n")
            and header[12:16] == b"IHDR"
            and len(header) == 24
        ):
            return struct.unpack(">II", header[16:24])
        if header.startswith(b"\xff\xd8"):
            stream.seek(2)
            while stream.read(1) == b"\xff":
                marker = stream.read(1)
                while marker == b"\xff":
                    marker = stream.read(1)
                if not marker or marker in (b"\xda", b"\xd9"):
                    break
                raw = stream.read(2)
                if len(raw) != 2:
                    break
                length = int.from_bytes(raw, "big")
                if length < 2:
                    break
                if marker[0] in {
                    0xC0,
                    0xC1,
                    0xC2,
                    0xC3,
                    0xC5,
                    0xC6,
                    0xC7,
                    0xC9,
                    0xCA,
                    0xCB,
                    0xCD,
                    0xCE,
                    0xCF,
                }:
                    data = stream.read(5)
                    if len(data) == 5:
                        h, w = struct.unpack(">HH", data[1:])
                        return w, h
                    break
                stream.seek(length - 2, 1)
    raise ValueError("无法读取图片尺寸，请使用完整的 PNG 或 JPEG。")


def read_header(stream):
    header = stream.read(20)
    if len(header) != 20:
        raise ValueError("GLB 文件不完整。")
    magic, version, length, count, tag = struct.unpack("<4sIII4s", header)
    if magic != b"glTF" or version != 2 or tag != b"JSON" or count > length - 20:
        raise ValueError("无效的 GLB 模型。")
    doc = json.loads(stream.read(count))
    for src in doc.get("images", []) + doc.get("buffers", []):
        uri = src.get("uri", "")
        if uri and not uri.startswith("data:"):
            raise ValueError(
                "GLB 含外部资源。请在 Blender 打开并打包贴图，再使用场景模型。"
            )
    counts = []
    for mesh in doc.get("meshes", []):
        total = 0
        for primitive in mesh["primitives"]:
            mode = primitive.get("mode", 4)
            n = doc["accessors"][
                primitive.get("indices", primitive["attributes"]["POSITION"])
            ]["count"]
            total += n // 3 if mode == 4 else max(0, n - 2) if mode in (5, 6) else 0
        counts.append(total)
    triangles = sum(
        counts[node["mesh"]] for node in doc.get("nodes", []) if "mesh" in node
    )
    if not triangles:
        raise ValueError("模型没有可处理的网格面。")
    return doc, triangles, length


def glb_info(path):
    with Path(path).open("rb") as stream:
        doc, triangles, size = read_header(stream)
        if size != Path(path).stat().st_size:
            raise ValueError("GLB 文件长度不符。")
        buffers = doc.get("buffers", [])
        if buffers and "uri" not in buffers[0]:
            chunk = stream.read(8)
            if len(chunk) != 8:
                raise ValueError("GLB 缺少几何数据。")
            length, tag = struct.unpack("<I4s", chunk)
            if (
                tag != b"BIN\0"
                or not buffers[0]["byteLength"] <= length <= size - stream.tell()
            ):
                raise ValueError("GLB 几何数据不完整。")
        for view in doc.get("bufferViews", []):
            offset, count = view.get("byteOffset", 0), view["byteLength"]
            if (
                min(offset, count) < 0
                or offset + count > buffers[view["buffer"]]["byteLength"]
            ):
                raise ValueError("GLB 引用的几何或贴图数据不完整。")
    return triangles


def decoded_image_size(path):
    # Blender ships OpenImageIO on both supported platforms. Decode off the scene thread.
    import OpenImageIO as oiio

    image = oiio.ImageInput.open(str(path))
    if image is None:
        oiio.geterror()
        raise ValueError("图片无法解码，请继续接收原任务。")
    try:
        spec = image.spec()
        if (
            spec.width <= 0
            or spec.height <= 0
            or any(
                image.read_scanlines(
                    y, min(y + 128, spec.height), 0, 0, spec.nchannels, "uint8"
                )
                is None
                for y in range(0, spec.height, 128)
            )
            or image.has_error
        ):
            image.geterror()
            raise ValueError("图片数据不完整，请继续接收原任务。")
        return [spec.width, spec.height]
    finally:
        image.close()


def _matrix(node):
    if "matrix" in node:
        return node["matrix"]
    x, y, z, w = node.get("rotation", (0, 0, 0, 1))
    a, b, c = node.get("scale", (1, 1, 1))
    return [
        a * (1 - 2 * y * y - 2 * z * z),
        a * (2 * x * y + 2 * z * w),
        a * (2 * x * z - 2 * y * w),
        0,
        b * (2 * x * y - 2 * z * w),
        b * (1 - 2 * x * x - 2 * z * z),
        b * (2 * y * z + 2 * x * w),
        0,
        c * (2 * x * z + 2 * y * w),
        c * (2 * y * z - 2 * x * w),
        c * (1 - 2 * x * x - 2 * y * y),
        0,
        *node.get("translation", (0, 0, 0)),
        1,
    ]


def _primitives(doc):
    nodes = doc.get("nodes", [])
    stack = [(i, _matrix({})) for i in doc["scenes"][doc.get("scene", 0)]["nodes"]]
    seen = set()
    while stack:
        i, parent = stack.pop()
        if i in seen:
            continue
        seen.add(i)
        node = nodes[i]
        m = _matrix(node)
        world = [
            sum(parent[k * 4 + r] * m[c * 4 + k] for k in range(4))
            for c in range(4)
            for r in range(4)
        ]
        stack.extend((child, world) for child in node.get("children", []))
        if "mesh" in node:
            for primitive in doc["meshes"][node["mesh"]]["primitives"]:
                if primitive.get("mode", 4) == 4:
                    yield primitive, world


def _reader(doc, data, start, index, fmt):
    a = doc["accessors"][index]
    view = doc["bufferViews"][a["bufferView"]]
    if view["buffer"] != 0 or "sparse" in a or view.get("extensions"):
        raise ValueError("compressed buffer")
    base = start + view.get("byteOffset", 0) + a.get("byteOffset", 0)
    unpack = struct.Struct("<" + fmt)
    stride = view.get("byteStride", unpack.size)

    def read(n):
        if not 0 <= n < a["count"]:
            raise ValueError("invalid vertex index")
        return unpack.unpack_from(data, base + n * stride)

    return a["count"], read


def _project(doc, data, start):
    triangles = []
    for prim, m in _primitives(doc):
        pos = prim["attributes"]["POSITION"]
        if doc["accessors"][pos]["componentType"] != 5126:
            continue
        n, point = _reader(doc, data, start, pos, "fff")
        indices = None
        if "indices" in prim:
            idx = prim["indices"]
            fmt = {5121: "B", 5123: "H", 5125: "I"}[
                doc["accessors"][idx]["componentType"]
            ]
            n, indices = _reader(doc, data, start, idx, fmt)
        step = max(1, (n // 3) // 1200)
        for t in range(0, n // 3, step):
            face = []
            for j in range(3 * t, 3 * t + 3):
                x, y, z = point(indices(j)[0] if indices else j)
                a, b, c = [
                    m[r] * x + m[r + 4] * y + m[r + 8] * z + m[r + 12] for r in range(3)
                ]
                face.append(
                    (
                        0.82 * a - 0.57 * c,
                        -0.28 * a + 0.87 * b - 0.40 * c,
                        0.50 * a + 0.49 * b + 0.71 * c,
                    )
                )
            triangles.append(face)
        if len(triangles) > 4500:
            break
    return triangles


def _png(faces, target):
    size = 144
    x0 = min(pt[0] for f in faces for pt in f)
    y0 = min(pt[1] for f in faces for pt in f)
    width = max(pt[0] for f in faces for pt in f) - x0
    height = max(pt[1] for f in faces for pt in f) - y0
    scale = (size - 14) / max(width, height, 1e-8)
    pixels = [bytearray(size * 4) for _ in range(size)]
    for face in sorted(faces, key=lambda f: sum(p[2] for p in f)):
        a, b, c = face
        ux, uy, uz = [b[i] - a[i] for i in range(3)]
        vx, vy, vz = [c[i] - a[i] for i in range(3)]
        nx, ny, nz = uy * vz - uz * vy, uz * vx - ux * vz, ux * vy - uy * vx
        length = math.sqrt(nx * nx + ny * ny + nz * nz)
        if length < 1e-15:
            continue
        light = round(118 + 95 * abs((-0.32 * nx + 0.62 * ny + 0.71 * nz) / length))
        color = bytes((light, min(light + 3, 255), min(light + 9, 255), 255))
        pts = [
            (
                (p[0] - x0 - width / 2) * scale + size / 2,
                size / 2 - (p[1] - y0 - height / 2) * scale,
            )
            for p in face
        ]
        for y in range(
            max(0, math.ceil(min(p[1] for p in pts))),
            min(size, math.ceil(max(p[1] for p in pts))),
        ):
            hits = []
            for j, (x, h) in enumerate(pts):
                x2, h2 = pts[j - 1]
                if min(h, h2) <= y < max(h, h2):
                    hits.append(x + (x2 - x) * (y - h) / (h2 - h))
            if len(hits) >= 2:
                left = max(0, math.ceil(min(hits)))
                right = min(size, math.ceil(max(hits)))
                if right > left:
                    pixels[y][left * 4 : right * 4] = color * (right - left)

    def chunk(name, body):
        return (
            struct.pack(">I", len(body))
            + name
            + body
            + struct.pack(">I", zlib.crc32(name + body))
        )

    content = b"\x89PNG\r\n\x1a\n" + chunk(
        b"IHDR", struct.pack(">IIBBBBB", size, size, 8, 6, 0, 0, 0)
    )
    target.write_bytes(
        content
        + chunk(b"IDAT", zlib.compress(b"".join(b"\0" + row for row in pixels)))
        + chunk(b"IEND", b"")
    )


def thumbnail(path, target):
    try:
        with path.open("rb") as f:
            doc, _, _ = read_header(f)
            block = f.read(8)
            if len(block) != 8 or block[4:] != b"BIN\0":
                return False
            start = f.tell()
            with mmap.mmap(f.fileno(), 0, access=mmap.ACCESS_READ) as data:
                faces = _project(doc, data, start)
        if faces:
            _png(faces, target)
            return True
    except (ValueError, IndexError, KeyError, TypeError, OverflowError, struct.error):
        # Compressed or unsupported vertex storage can still be imported by Blender.
        pass
    return False
