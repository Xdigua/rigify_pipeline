import hashlib
import json
import math
import os
import shutil
import subprocess
import tempfile
import platform
import struct
import uuid
import zlib

try:  # NumPy 可选：缺失时整套引擎退回 4.1.5 的纯 Python 逐块实现
    import numpy as np
except Exception:  # pragma: no cover - 只有 numpy 不可用的 Blender 会走到
    np = None

MAGIC = 0xA7
VERSION = 2
LEGACY_VERSION = 1
GRID = 16
DCT_STEP = 10.0
SVD_RATIO_STEP = 0.12
DCT_SIZE = 8

MID_FREQ = ((2, 3), (3, 2), (3, 3), (2, 4))

PAYLOAD_BITS = 64
PASSES = 5
CELL = 32
CELL_DELTA = 10.0
CELL_MIN = 16
CELL_MAX = 32
def machine_id():
    """这台机器的短 ID：泄漏时按它反查是谁的副本。"""
    try:
        seed = "%s|%s" % (uuid.getnode(), platform.node())
    except Exception:
        seed = "unknown"
    return hashlib.sha256(seed.encode("utf-8")).hexdigest()[:8].upper()


def trace_text(machine=None):
    """给定机器 ID（或默认本机），返回可以拿去 read_rgb/read_blocks 校验的那串文本。"""
    ident = str(machine or machine_id()).strip().upper()
    return "MikuMikuToon BVan 2026-10 %s" % ident


WATERMARK_TEXT = trace_text()


def _dct_matrix(size=DCT_SIZE):
    factor = math.pi / (2.0 * size)
    matrix = []
    for u in range(size):
        scale = math.sqrt(1.0 / size) if u == 0 else math.sqrt(2.0 / size)
        matrix.append([scale * math.cos((2 * x + 1) * u * factor) for x in range(size)])
    return matrix


DCT = _dct_matrix()
DCT_NP = np.asarray(DCT, dtype=np.float64) if np is not None else None


def _dct2(block):
    return DCT_NP @ block @ DCT_NP.T


def _idct2(block):
    return DCT_NP.T @ block @ DCT_NP


def _check16(raw, version=VERSION):
    """16 位校验位：v2 用 blake2s 的独立 16 bit，v1 沿用 crc32 低 16 位（旧图兼容）。"""
    if int(version) == LEGACY_VERSION:
        return zlib.crc32(raw) & 0xFFFF
    return int.from_bytes(hashlib.blake2s(raw, digest_size=2).digest(), "big")


def payload_bits(text):
    raw = text.encode("utf-8")
    digest = zlib.crc32(raw) & 0xFFFFFFFF
    check = _check16(raw, VERSION)
    value = (MAGIC << 56) | (VERSION << 48) | (check << 32) | digest
    return [(value >> (PAYLOAD_BITS - 1 - i)) & 1 for i in range(PAYLOAD_BITS)]


def _luma(image):
    if np is None:
        return _py_luma(image)
    array = image if isinstance(image, np.ndarray) else np.asarray(image, dtype=np.float64)
    if array.ndim == 2:
        return np.asarray(array, dtype=np.float64)
    flat = np.ascontiguousarray(array[:, :, :3])
    if flat.dtype != np.float64:
        return (flat.astype(np.float32) @ _LUMA_W32).astype(np.float64)
    return 0.299 * flat[:, :, 0] + 0.587 * flat[:, :, 1] + 0.114 * flat[:, :, 2]


def _cell_of_block(by, bx, height, width):
    row = min(int((by * GRID) // max(height, 1)), GRID - 1)
    col = min(int((bx * GRID) // max(width, 1)), GRID - 1)
    return row * GRID + col


def _qim_put(value, bit, step):
    index = value / step
    nearest = int(round(index))
    best = None
    for candidate in (nearest - 1, nearest, nearest + 1):
        if candidate % 2 == bit:
            distance = abs(candidate * step - value)
            if best is None or distance < best[0]:
                best = (distance, candidate)
    return best[1] * step


def _qim_get(value, step):
    return int(round(value / step)) % 2


def _bits_grid(bits):
    """(GRID, GRID) 位图：cell -> bit。"""
    return np.asarray(_bits_of_cells(bits), dtype=np.int64).reshape(GRID, GRID)


def _cell_grids(height, width, bh, bw, block=DCT_SIZE):
    """每个块所属 cell 的 (bh, bw) 索引图，公式与 _cell_of_block 相同。

    block 是该层块边长：DCT 用 DCT_SIZE(8)，DWT 的 2x2 均值块用 DWT_BLOCK(2)。
    """
    by = np.arange(bh, dtype=np.int64) * block
    bx = np.arange(bw, dtype=np.int64) * block
    rows = np.minimum((by * GRID) // max(height, 1), GRID - 1)
    cols = np.minimum((bx * GRID) // max(width, 1), GRID - 1)
    return rows[:, None] * GRID + cols[None, :]


def _qim_put_arr(values, bits, step):
    """_qim_put 的批量版本：候选顺序（nearest-1, nearest, nearest+1）与四舍六入五成双都保持一致。"""
    nearest = np.rint(values / step).astype(np.int64)
    best_value = nearest.astype(np.float64)
    best_distance = np.full(best_value.shape, np.inf)
    for offset in (-1, 0, 1):
        candidate = nearest + offset
        distance = np.abs(candidate * step - values)
        take = ((candidate % 2) == bits) & (distance < best_distance)
        best_distance = np.where(take, distance, best_distance)
        best_value = np.where(take, candidate, best_value)
    return best_value * step


def _qim_get_arr(values, step):
    return np.rint(values / step).astype(np.int64) % 2


_LUMA_W = np.asarray([0.299, 0.587, 0.114], dtype=np.float64) if np is not None else None
_LUMA_W32 = np.asarray([0.299, 0.587, 0.114], dtype=np.float32) if np is not None else None
_MID_U = tuple(u for u, _v in MID_FREQ)
_MID_V = tuple(v for _u, v in MID_FREQ)


def _dct_blocks(plane, bh, bw):
    """(bh*8, bw*8) 平面 -> (N, 8, 8) 块张量，块顺序为行优先。"""
    view = np.asarray(plane[:bh * DCT_SIZE, :bw * DCT_SIZE], dtype=np.float64).reshape(
        bh, DCT_SIZE, bw, DCT_SIZE).transpose(0, 2, 1, 3)
    return np.ascontiguousarray(view).reshape(-1, DCT_SIZE, DCT_SIZE)


def _mid_coeffs(blocks):
    """只算 MID_FREQ 的 4 个坐标：返回 (N, 4)。"""
    columns = DCT_NP.T[:, _MID_V]
    rows_t = DCT_NP[_MID_U, :].T
    half = np.matmul(blocks.reshape(-1, DCT_SIZE), columns).reshape(-1, DCT_SIZE, len(MID_FREQ))
    out = np.empty((half.shape[0], len(MID_FREQ)), dtype=np.float64)
    for index in range(len(MID_FREQ)):
        np.matmul(half[:, :, index], rows_t[:, index], out=out[:, index])
    return out


def _mid_delta(delta_coeffs):
    """4 个坐标的系数增量 -> 空域增量块 (N, 8, 8)。"""
    rows = DCT_NP[_MID_U, :]
    cols = DCT_NP[_MID_V, :]
    kernel = np.einsum("qj,qk->jkq", rows, cols).reshape(DCT_SIZE * DCT_SIZE, len(MID_FREQ))
    return np.matmul(delta_coeffs, kernel.T).reshape(-1, DCT_SIZE, DCT_SIZE)


def _blocks_to_plane(blocks, bh, bw):
    return blocks.reshape(bh, bw, DCT_SIZE, DCT_SIZE).transpose(0, 2, 1, 3).reshape(
        bh * DCT_SIZE, bw * DCT_SIZE)


def _bits_of_cells(bits):
    return [bits[i % len(bits)] for i in range(GRID * GRID)]


def _vote(votes, bits_len):
    if np is None:
        return _py_vote(votes, bits_len)
    table = np.asarray(votes, dtype=np.int64).reshape(GRID * GRID, 2)
    index = np.arange(GRID * GRID, dtype=np.int64) % max(1, bits_len)
    one = np.bincount(index, weights=table[:, 1], minlength=bits_len).astype(np.int64)
    zero = np.bincount(index, weights=table[:, 0], minlength=bits_len).astype(np.int64)
    total = one + zero
    bits = (one >= zero).astype(np.int64).tolist()
    confidence = np.where(total > 0, np.maximum(one, zero) / np.maximum(total, 1), 0.0)
    return bits, float(np.mean(confidence)) if bits_len else 0.0


def embed_dct(luma, bits, step=DCT_STEP):
    if np is None:
        return _py_embed_dct(luma, bits, step)
    height, width = luma.shape
    out = np.array(luma, dtype=np.float64, copy=True)
    usable_h = height - height % DCT_SIZE
    usable_w = width - width % DCT_SIZE
    if usable_h <= 0 or usable_w <= 0:
        return out
    bh, bw = usable_h // DCT_SIZE, usable_w // DCT_SIZE
    blocks = _dct_blocks(out, bh, bw)
    coeffs = _mid_coeffs(blocks)
    want = _bits_grid(bits).ravel()[_cell_grids(height, width, bh, bw)].ravel()
    delta = _qim_put_arr(coeffs, want[:, None], step) - coeffs
    touched = np.any(delta != 0.0, axis=1)
    if touched.any():
        patches = blocks + _mid_delta(delta)
        np.clip(patches, 0.0, 255.0, out=patches)
        if not touched.all():
            patches[~touched] = blocks[~touched]
        out[:usable_h, :usable_w] = _blocks_to_plane(patches, bh, bw)
    return out


def read_dct(luma, bits_len=PAYLOAD_BITS, step=DCT_STEP):
    if np is None:
        return _py_read_dct(luma, bits_len, step)
    height, width = luma.shape
    usable_h = height - height % DCT_SIZE
    usable_w = width - width % DCT_SIZE
    if usable_h <= 0 or usable_w <= 0:
        return None, 0.0
    bh, bw = usable_h // DCT_SIZE, usable_w // DCT_SIZE
    coeffs = _mid_coeffs(_dct_blocks(luma, bh, bw))
    return _dct_vote(_qim_get_arr(coeffs, step), height, width, bh, bw, bits_len)


def _dct_vote(bit, height, width, bh, bw, bits_len=PAYLOAD_BITS):
    """由已算好的块级位投票成 payload 位（read_dct 与 _repair 共用，省一次整帧 DCT）。"""
    cells = np.repeat(_cell_grids(height, width, bh, bw).ravel(), len(MID_FREQ))
    counts = np.bincount(cells * 2 + bit.ravel(), minlength=GRID * GRID * 2)
    return _vote(counts.reshape(GRID * GRID, 2), bits_len)


def _haar_ll(luma):
    height, width = luma.shape
    height -= height % 2
    width -= width % 2
    block = luma[:height, :width].reshape(height // 2, 2, width // 2, 2)
    ll = (block[:, 0, :, 0] + block[:, 0, :, 1]
          + block[:, 1, :, 0] + block[:, 1, :, 1]) * 0.25
    return ll, (height, width)


SVD_RATIO_STEP = 0.12


def _ratio_put(s0, s1, bit, step):
    if s1 <= 1e-6:
        return s0
    ratio = s0 / s1
    index = int(round((ratio - 1.0) / step))
    if index % 2 != bit:
        index += 1
    ratio = max(1.0, 1.0 + index * step)
    return ratio * s1


def _ratio_get(s0, s1, step):
    if s1 <= 1e-6:
        return None
    return int(round((s0 / s1 - 1.0) / step)) % 2


def embed_svd(luma, bits, step=SVD_RATIO_STEP):
    ll, (height, width) = _haar_ll(luma)
    if min(ll.shape) < DCT_SIZE:
        return luma.copy()
    out_ll = ll.copy()
    ll_h, ll_w = ll.shape
    usable_h = ll_h - ll_h % DCT_SIZE
    usable_w = ll_w - ll_w % DCT_SIZE
    if usable_h <= 0 or usable_w <= 0:
        return luma.copy()
    bit_of_cell = _bits_of_cells(bits)
    for by in range(0, usable_h, DCT_SIZE):
        for bx in range(0, usable_w, DCT_SIZE):
            coeffs = _dct2(out_ll[by:by + DCT_SIZE, bx:bx + DCT_SIZE])
            u, singular, vh = np.linalg.svd(coeffs)
            if singular[1] <= 1e-3:
                continue
            cell = _cell_of_block(by, bx, ll_h, ll_w)
            singular[0] = _ratio_put(singular[0], singular[1],
                                     int(bit_of_cell[cell]), step)
            out_ll[by:by + DCT_SIZE, bx:bx + DCT_SIZE] = _idct2((u * singular) @ vh)
    delta = np.repeat(np.repeat(out_ll - ll, 2, axis=0), 2, axis=1)
    out = luma.copy()
    out[:height, :width] = np.clip(out[:height, :width] + delta, 0.0, 255.0)
    return out


def read_svd(luma, bits_len=PAYLOAD_BITS, step=SVD_RATIO_STEP):
    ll, _shape = _haar_ll(luma)
    if min(ll.shape) < DCT_SIZE:
        return None, 0.0
    ll_h, ll_w = ll.shape
    usable_h = ll_h - ll_h % DCT_SIZE
    usable_w = ll_w - ll_w % DCT_SIZE
    votes = np.zeros((GRID * GRID, 2), dtype=np.int32)
    for by in range(0, usable_h, DCT_SIZE):
        for bx in range(0, usable_w, DCT_SIZE):
            coeffs = _dct2(ll[by:by + DCT_SIZE, bx:bx + DCT_SIZE])
            singular = np.linalg.svd(coeffs, compute_uv=False)
            bit = _ratio_get(singular[0], singular[1], step)
            if bit is None:
                continue
            cell = _cell_of_block(by, bx, ll_h, ll_w)
            votes[cell, bit] += 1
    return _vote(votes, bits_len)



def _ratio_put_mid(s0, s1, bit, step):
    if s1 <= 1e-6:
        return s0
    index = int(round((s0 / s1 - 1.0) / step))
    if index % 2 != bit:
        index += 1
    target = 1.0 + (index + 0.5) * step
    return max(0.05, target) * s1


def embed_svd_repaired(plane, bits, step=SVD_RATIO_STEP, passes=4):
    ll, (height, width) = _haar_ll(plane)
    if min(ll.shape) < DCT_SIZE:
        return plane.copy()
    ll_h, ll_w = ll.shape
    usable_h = ll_h - ll_h % DCT_SIZE
    usable_w = ll_w - ll_w % DCT_SIZE
    if usable_h <= 0 or usable_w <= 0:
        return plane.copy()
    bit_of_cell = _bits_of_cells(bits)
    best_ll = ll.copy()
    for _ in range(max(1, passes)):
        out_ll = best_ll.copy()
        for by in range(0, usable_h, DCT_SIZE):
            for bx in range(0, usable_w, DCT_SIZE):
                coeffs = _dct2(out_ll[by:by + DCT_SIZE, bx:bx + DCT_SIZE])
                u, singular, vh = np.linalg.svd(coeffs)
                if singular[1] <= 1e-3:
                    continue
                want = int(bit_of_cell[_cell_of_block(by, bx, ll_h, ll_w)])
                singular[0] = _ratio_put_mid(singular[0], singular[1], want, step)
                out_ll[by:by + DCT_SIZE, bx:bx + DCT_SIZE] = _idct2((u * singular) @ vh)
        delta = np.repeat(np.repeat(out_ll - ll, 2, axis=0), 2, axis=1)
        candidate = plane.copy()
        candidate[:height, :width] = np.clip(plane[:height, :width] + delta, 0.0, 255.0)
        quantised = np.round(candidate)
        read, _conf = read_svd(quantised, step=step)
        if read is not None and read == bits:
            return candidate
        best_ll = _haar_ll(quantised)[0]
    return candidate

def decode_payload(bits):
    value = 0
    for bit in bits[:PAYLOAD_BITS]:
        value = (value << 1) | int(bit)
    version = (value >> 48) & 0xFF
    return {"magic": (value >> 56) & 0xFF,
            "version": version,
            "crc": (value >> 32) & 0xFFFF,
            "digest": value & 0xFFFFFFFF,
            "ok": ((value >> 56) & 0xFF) == MAGIC and version in (LEGACY_VERSION, VERSION)}


def payload_matches(bits, text):
    got = decode_payload(bits)
    if not got["ok"]:
        return False
    raw = text.encode("utf-8") if isinstance(text, str) else bytes(text)
    return (got["digest"] == (zlib.crc32(raw) & 0xFFFFFFFF)
            and got["crc"] == _check16(raw, got["version"]))


PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
TEXT_KEY = b"MikuMikuToon"


def write_metadata(path, text):
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError:
        return False
    if not data.startswith(PNG_SIGNATURE):
        return False
    chunk = TEXT_KEY + b"\x00" + text.encode("utf-8", "replace")
    payload = (struct.pack(">I", len(chunk)) + b"tEXt" + chunk
               + struct.pack(">I", zlib.crc32(b"tEXt" + chunk) & 0xFFFFFFFF))
    end = data.rfind(b"IEND")
    if end < 4:
        return False
    patched = data[:end - 4] + payload + data[end - 4:]
    with open(path, "wb") as handle:
        handle.write(patched)
    return True


def read_metadata(path):
    try:
        with open(path, "rb") as handle:
            data = handle.read()
    except OSError:
        return None
    if not data.startswith(PNG_SIGNATURE):
        return None
    position = len(PNG_SIGNATURE)
    while position + 8 <= len(data):
        length = struct.unpack(">I", data[position:position + 4])[0]
        kind = data[position + 4:position + 8]
        body = data[position + 8:position + 8 + length]
        if kind == b"tEXt" and body.startswith(TEXT_KEY + b"\x00"):
            return body.split(b"\x00", 1)[1].decode("utf-8", "replace")
        if kind == b"IEND":
            break
        position += 12 + length
    return None

def _repair(work, quantise, bits, step, passes=PASSES):
    if np is None:
        return _py_repair(work, quantise, bits, step, passes)
    height, width = work.shape
    usable_h = height - height % DCT_SIZE
    usable_w = width - width % DCT_SIZE
    best = work
    if usable_h <= 0 or usable_w <= 0:
        return best
    bh, bw = usable_h // DCT_SIZE, usable_w // DCT_SIZE
    want = _bits_grid(bits).ravel()[_cell_grids(height, width, bh, bw)].ravel()
    for _ in range(max(1, passes)):
        current = quantise(best)
        blocks = _dct_blocks(current, bh, bw)
        coeffs = _mid_coeffs(blocks)
        bit = _qim_get_arr(coeffs, step)
        read, _conf = _dct_vote(bit, height, width, bh, bw, len(bits))
        if read is not None and read == bits:
            return best
        wrong = bit != want[:, None]
        touched = wrong.any(axis=1)
        if not touched.any():
            best = current
            continue
        nudged = coeffs + np.where(want[:, None] != 0, step * 0.5, -step * 0.5)
        delta = np.where(wrong, _qim_put_arr(nudged, want[:, None], step) - coeffs, 0.0)
        patches = np.clip(blocks + _mid_delta(delta), 0.0, 255.0)
        merged = np.where(touched[:, None, None], patches, blocks)
        refreshed = current.copy()
        refreshed[:usable_h, :usable_w] = _blocks_to_plane(merged, bh, bw)
        best = refreshed
    return best


def _int_base(array):
    """uint8 图像返回 int16 副本（整数快路径），其它类型返回 None。"""
    if isinstance(array, np.ndarray) and array.dtype == np.uint8 and array.ndim == 3:
        return array.astype(np.int16)
    return None


def _make_quantise(array, work, cache=None):
    """模拟「存成 PNG 再读回」的量化：clip 到 0..255 后按 uint8 截断，再取 luma。"""
    base = _int_base(array)
    if base is not None:
        def quantise(plane):
            out = _blend_from_base(base, plane - work)
            if cache is not None:
                cache["plane"] = plane
                cache["out"] = out
            return _luma(out)
        return quantise
    source = np.asarray(array, dtype=np.float64)

    def quantise(plane):
        return _luma(np.clip(source + (plane - work)[:, :, None], 0, 255).astype(np.uint8))
    return quantise


def _blend_from_base(base, delta):
    shift = np.floor(delta).astype(np.int16)
    out = base + shift[:, :, None]
    np.clip(out, 0, 255, out=out)
    return out.astype(np.uint8)


def _blend(array, delta):
    """把 luma 增量加回原图：整数图走 int16，与 clip(px + d) 后截断等价。"""
    base = _int_base(array)
    if base is not None:
        return _blend_from_base(base, delta)
    return np.clip(np.asarray(array, dtype=np.float64) + delta[:, :, None],
                   0, 255).astype(np.uint8)


def embed_rgb(rgb, text=WATERMARK_TEXT, step=DCT_STEP):
    if np is None:
        return _py_embed_rgb(rgb, text, step)
    array = rgb if isinstance(rgb, np.ndarray) else np.asarray(rgb)
    work = _luma(array)
    bits = payload_bits(text)
    cache = {}
    candidate = embed_dwt_repaired(embed_dct(work, bits, step=step), bits)
    candidate = _repair(candidate, _make_quantise(array, work, cache), bits, step)
    final = embed_dwt_repaired(candidate, bits)
    if final is candidate and cache.get("plane") is candidate:
        return cache["out"]  # 量化那一步算出的 uint8 结果已经是最新，直接复用
    return _blend(array, final - work)


def srgb_from_linear(linear):
    """bpy 的 image.pixels 是线性光，水印要嵌在文件里的 sRGB 空间才对得上。"""
    if np is None:
        return _py_map_nested(linear, _srgb_one)
    value = np.clip(np.asarray(linear, dtype=np.float64), 0.0, 1.0)
    return np.where(value <= 0.0031308, value * 12.92, 1.055 * np.power(value, 1.0 / 2.4) - 0.055)


def read_pixels(pixels, text=WATERMARK_TEXT):
    """给 bpy 的 image.pixels 用：直接按 0..1 当成文件值来校验。"""
    if np is None:
        return _py_read_pixels(pixels, text)
    array = np.asarray(pixels, dtype=np.float64)
    if array.ndim == 3 and array.shape[2] >= 3:
        array = array[:, :, :3]
    return read_rgb(array * 255.0, text)


def read_rgb(rgb, text=WATERMARK_TEXT):
    plane = _luma(rgb)
    dct_bits, dct_conf = read_dct(plane)
    dwt_bits, dwt_conf = read_dwt(plane)
    return {"dct": bool(dct_bits) and payload_matches(dct_bits, text),
            "dct_confidence": float(dct_conf),
            "dwt": bool(dwt_bits) and payload_matches(dwt_bits, text),
            "dwt_confidence": float(dwt_conf)}


def mark_file(path, text=WATERMARK_TEXT):
    import bpy
    if not path or not os.path.isfile(path) or not path.lower().endswith(".png"):
        return False
    image = bpy.data.images.load(path, check_existing=False)
    try:
        width, height = image.size
        if width < 64 or height < 64:
            return False
        buffer = np.empty(width * height * 4, dtype=np.float32)
        image.pixels.foreach_get(buffer)
        pixels = buffer.reshape(height, width, 4)[::-1]
        # 8-bit PNG 通过 bpy 读出来的 pixels 就是文件里的值（0..1），不要再做一次 sRGB 变换。
        rgb = np.clip(np.array(pixels[:, :, :3], dtype=np.float64) * 255.0, 0, 255)
        marked = embed_rgb(rgb, text)
        pixels[:, :, :3] = (marked / 255.0).astype(np.float32)
        image.pixels.foreach_set(np.ascontiguousarray(pixels[::-1]).ravel())
        image.filepath_raw = path
        image.file_format = "PNG"
        image.save()
    except Exception:
        return False
    finally:
        bpy.data.images.remove(image)
    write_metadata(path, text)
    return True

DWT_STEP = 2.0
DWT_BLOCK = 2


def _ll_mean(block):
    return float(block.sum()) / (DWT_BLOCK * DWT_BLOCK)


def _put_mean(block, bit, step):
    mean = _ll_mean(block)
    index = int(round(mean / step))
    if index % 2 != bit:
        index += 1
    target = index * step
    delta = target - mean
    if abs(delta) < step * 0.35:
        target = mean + (step * 0.6 if target >= mean else -step * 0.6)
        delta = target - mean
    out = np.clip(block + delta, 0.0, 255.0)
    return out


def _put_mean_arr(means, bits, step):
    """_put_mean 的批量版本：返回每个 2×2 块的均值偏移（含 0.35 步长回拉规则）。"""
    index = np.rint(means / step)
    index = np.where(index.astype(np.int64) % 2 != bits, index + 1.0, index)
    target = index * step
    delta = target - means
    bumped = means + np.where(target >= means, step * 0.6, -step * 0.6)
    return np.where(np.abs(delta) < step * 0.35, bumped - means, delta)


def _dwt_means(plane, bh, bw):
    """2×2 块均值 (bh, bw)：跨步子视图相加，避免 4D reshape 归约的开销。"""
    view = plane[:bh * DWT_BLOCK, :bw * DWT_BLOCK]
    total = view[0::2, 0::2] + view[1::2, 0::2] + view[0::2, 1::2] + view[1::2, 1::2]
    total *= 0.25
    return total


def _dwt_apply(plane, shift, bh, bw):
    """把 (bh, bw) 的均值偏移铺到 2×2 像素上并逐像素 clip 到 0..255（原地写）."""
    usable_h, usable_w = bh * DWT_BLOCK, bw * DWT_BLOCK
    for dy in range(DWT_BLOCK):
        for dx in range(DWT_BLOCK):
            tile = plane[dy:usable_h:DWT_BLOCK, dx:usable_w:DWT_BLOCK]
            np.clip(tile + shift, 0.0, 255.0, out=tile)


def embed_dwt(plane, bits, step=DWT_STEP):
    if np is None:
        return _py_embed_dwt(plane, bits, step)
    height, width = plane.shape
    size = DWT_BLOCK
    out = np.array(plane, dtype=np.float64, copy=True)
    usable_h = height - height % size
    usable_w = width - width % size
    if usable_h <= 0 or usable_w <= 0:
        return out
    bh, bw = usable_h // size, usable_w // size
    means = _dwt_means(out, bh, bw)
    want = _bits_grid(bits).ravel()[_cell_grids(height, width, bh, bw, block=DWT_BLOCK)]
    shift = _put_mean_arr(means, want, step)
    _dwt_apply(out, shift, bh, bw)
    return out


def read_dwt(plane, bits_len=PAYLOAD_BITS, step=DWT_STEP):
    if np is None:
        return _py_read_dwt(plane, bits_len, step)
    height, width = plane.shape
    size = DWT_BLOCK
    usable_h = height - height % size
    usable_w = width - width % size
    if usable_h <= 0 or usable_w <= 0:
        return None, 0.0
    bh, bw = usable_h // size, usable_w // size
    means = _dwt_means(np.asarray(plane, dtype=np.float64), bh, bw)
    return _dwt_bits(means, height, width, bh, bw, bits_len, step)


def _dwt_bits(means, height, width, bh, bw, bits_len=PAYLOAD_BITS, step=DWT_STEP):
    """由已算好的 2x2 均值图投票成 payload 位。"""
    bit = np.rint(means / step).astype(np.int64) % 2
    cells = _cell_grids(height, width, bh, bw, block=DWT_BLOCK).ravel()
    counts = np.bincount(cells * 2 + bit.ravel(), minlength=GRID * GRID * 2)
    return _vote(counts.reshape(GRID * GRID, 2), bits_len)


def embed_dwt_repaired(plane, bits, step=DWT_STEP, passes=3):
    if np is None:
        return _py_embed_dwt_repaired(plane, bits, step, passes)
    best = embed_dwt(plane, bits, step=step)
    height, width = np.shape(best)
    size = DWT_BLOCK
    usable_h = height - height % size
    usable_w = width - width % size
    if usable_h <= 0 or usable_w <= 0:
        return best
    bh, bw = usable_h // size, usable_w // size
    want = _bits_grid(bits).ravel()[_cell_grids(height, width, bh, bw, block=DWT_BLOCK)]
    for _ in range(max(1, passes)):
        quantised = np.rint(best)
        means = _dwt_means(quantised, bh, bw)
        read, _conf = _dwt_bits(means, height, width, bh, bw, len(bits), step)
        if read is not None and read == bits:
            return best
        current = np.rint(means / step).astype(np.int64) % 2
        shift = np.where(current == want, 0.0, _put_mean_arr(means, want, step))
        refreshed = quantised.copy()
        _dwt_apply(refreshed, shift, bh, bw)
        best = refreshed
    return best


FFMPEG_NAMES = ("ffmpeg", "ffmpeg.exe")
FFPROBE_NAMES = ("ffprobe", "ffprobe.exe")
FFMPEG_HINTS = (
    os.path.join(os.environ.get("LOCALAPPDATA", ""), "Microsoft", "WinGet", "Links", "ffmpeg.exe"),
    os.path.join(os.environ.get("ProgramFiles", ""), "ffmpeg", "bin", "ffmpeg.exe"),
    os.path.join(os.environ.get("ProgramFiles(x86)", ""), "ffmpeg", "bin", "ffmpeg.exe"),
    "C:\ffmpeg\bin\ffmpeg.exe",
)


def find_tool(names, hints=()):
    override = os.environ.get("MMT_FFMPEG")
    if override and os.path.isfile(override):
        return override
    for name in names:
        found = shutil.which(name)
        if found:
            return found
    for hint in hints:
        if hint and os.path.isfile(hint):
            return hint
    return ""


def find_ffmpeg():
    return find_tool(FFMPEG_NAMES, FFMPEG_HINTS)


def find_ffprobe():
    ffmpeg = find_ffmpeg()
    if ffmpeg:
        probe = os.path.join(os.path.dirname(ffmpeg), os.path.basename(ffmpeg).replace("ffmpeg", "ffprobe"))
        if os.path.isfile(probe):
            return probe
    return find_tool(FFPROBE_NAMES, FFMPEG_HINTS)


def probe_video(path):
    probe = find_ffprobe()
    if not probe:
        return {}
    command = [probe, "-v", "error", "-select_streams", "v:0", "-show_entries",
               "stream=width,height,r_frame_rate,nb_frames", "-of", "json", path]
    try:
        done = subprocess.run(command, capture_output=True, timeout=120)
        payload = json.loads(done.stdout.decode("utf-8", "ignore") or "{}")
    except Exception:
        return {}
    streams = payload.get("streams") or []
    if not streams:
        return {}
    stream = streams[0]
    rate = stream.get("r_frame_rate") or "30/1"
    try:
        numerator, _, denominator = rate.partition("/")
        fps = float(numerator) / float(denominator or 1)
    except Exception:
        fps = 30.0
    return {"width": int(stream.get("width") or 0), "height": int(stream.get("height") or 0), "fps": fps}


def embed_frame(rgb, text=WATERMARK_TEXT, step=None, delta=None):
    if np is None:
        return _py_embed_frame(rgb, text, delta if delta else 10.0)
    array = rgb if isinstance(rgb, np.ndarray) else np.asarray(rgb, dtype=np.float64)
    luma = _luma(array)
    bits = payload_bits(text)
    marked = embed_blocks(luma, bits, delta=delta if delta else 10.0)
    return np.clip(array + (marked - luma)[:, :, None], 0.0, 255.0)


def mark_video_metadata(path, text=WATERMARK_TEXT):
    ffmpeg = find_ffmpeg()
    if not ffmpeg or not os.path.isfile(path):
        return False
    folder = os.path.dirname(os.path.abspath(path))
    suffix = os.path.splitext(path)[1] or ".mp4"
    handle, temp = tempfile.mkstemp(prefix="mmt_wm_", suffix=suffix, dir=folder)
    os.close(handle)
    os.remove(temp)
    command = [ffmpeg, "-v", "error", "-y", "-i", path, "-c", "copy",
               "-metadata", "comment=%s" % text,
               "-metadata", "artist=%s" % text, temp]
    try:
        done = subprocess.run(command, capture_output=True, timeout=1800)
    except Exception:
        done = None
    if done is None or done.returncode != 0 or not os.path.isfile(temp) or os.path.getsize(temp) < 1024:
        if os.path.isfile(temp):
            os.remove(temp)
        return False
    try:
        os.replace(temp, path)
    except Exception:
        try:
            shutil.copyfile(temp, path)
            os.remove(temp)
        except Exception:
            return False
    return bool(video_metadata(path))


VIDEO_FRAME_MARK = True
VIDEO_FRAME_LIMIT = 1080
VIDEO_PROBE_FRAMES = 5


def video_duration(path):
    ffprobe = find_ffprobe()
    if not ffprobe or not os.path.isfile(path):
        return 0.0
    command = [ffprobe, "-v", "error", "-show_entries", "format=duration", "-of", "json", path]
    try:
        done = subprocess.run(command, capture_output=True, timeout=120)
        payload = json.loads(done.stdout.decode("utf-8", "ignore") or "{}")
        return float((payload.get("format") or {}).get("duration") or 0.0)
    except Exception:
        return 0.0


def read_video_frames(path, count=9):
    """沿时间轴均匀取 count 帧，返回 RGB float 数组列表。"""
    if np is None:
        return []
    ffmpeg = find_ffmpeg()
    info = probe_video(path)
    width = int(info.get("width") or 0)
    height = int(info.get("height") or 0)
    if not ffmpeg or width <= 0 or height <= 0 or not os.path.isfile(path):
        return []
    duration = float(info.get("duration") or 0.0) or video_duration(path)
    if duration > 0.2:
        times = [duration * (index + 0.5) / max(1, count) for index in range(max(1, count))]
    else:
        times = [0.0]
    frames = []
    for moment in times:
        command = [ffmpeg, "-v", "error", "-ss", "%.3f" % moment, "-i", path, "-frames:v", "1",
                   "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
        try:
            done = subprocess.run(command, capture_output=True, timeout=180)
        except Exception:
            continue
        data = done.stdout
        if len(data) < width * height * 3:
            continue
        frames.append(np.frombuffer(data[:width * height * 3], dtype=np.uint8)
                      .reshape(height, width, 3).astype(np.float64))
    return frames


def decode_video(path, text=WATERMARK_TEXT, count=9):
    """多帧投票：二次编码会把单帧的位打散，跨帧多数表决定生死。"""
    frames = read_video_frames(path, count)
    total = len(frames)
    if total == 0:
        return {"dct": False, "dwt": False, "dct_confidence": 0.0, "dwt_confidence": 0.0,
                "frames": 0, "dct_votes": 0, "dwt_votes": 0}
    dct_votes = dwt_votes = 0
    dct_confidence = dwt_confidence = 0.0
    for frame in frames:
        plane = _luma(frame)
        bits, conf = read_blocks(plane)
        dct_confidence = max(dct_confidence, float(conf))
        dwt_confidence = max(dwt_confidence, float(conf))
        if bits and payload_matches(bits, text):
            dct_votes += 1
        dct_bits, dct_conf = read_dct(plane)
        if dct_bits and payload_matches(dct_bits, text):
            dwt_votes += 1
    need = 1 if total <= 2 else max(2, total // 3)
    return {"dct": dct_votes >= need, "dwt": dwt_votes >= need,
            "dct_confidence": dct_confidence, "dwt_confidence": dwt_confidence,
            "frames": total, "dct_votes": dct_votes, "dwt_votes": dwt_votes}


def _read_raw_frames(ffmpeg, path, width, height, limit=8):
    command = [ffmpeg, "-v", "error", "-i", path, "-frames:v", str(limit),
               "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    try:
        done = subprocess.run(command, capture_output=True, timeout=180)
    except Exception:
        return []
    size = width * height * 3
    data = done.stdout
    frames = []
    for offset in range(0, len(data) - size + 1, size):
        frames.append(np.frombuffer(data[offset:offset + size], dtype=np.uint8)
                      .reshape(height, width, 3).astype(np.float64))
    return frames


def _h264_survives(ffmpeg, frames, crf, text):
    """把样本帧压成一段短 H.264 再解码，判断当前 delta 是否还能读出 payload。"""
    height, width = int(frames[0].shape[0]), int(frames[0].shape[1])
    folder = tempfile.mkdtemp(prefix="mmt_wm_probe_")
    temp = os.path.join(folder, "probe.mp4")
    try:
        command = [ffmpeg, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                   "-s", "%dx%d" % (width, height), "-r", "30", "-i", "-",
                   "-c:v", "libx264", "-preset", "veryfast", "-crf", str(int(crf)),
                   "-pix_fmt", "yuv420p", temp]
        data = b"".join(np.clip(frame, 0.0, 255.0).astype(np.uint8).tobytes() for frame in frames)
        done = subprocess.run(command, input=data, capture_output=True, timeout=300)
        if done.returncode != 0 or not os.path.isfile(temp):
            return None
        back = _read_raw_frames(ffmpeg, temp, width, height, limit=len(frames))
        if not back:
            return None
        hits = 0
        for frame in back:
            bits, _conf = read_blocks(_luma(frame))
            if bits and payload_matches(bits, text):
                hits += 1
        return hits * 2 >= len(back)
    except Exception:
        return None
    finally:
        shutil.rmtree(folder, ignore_errors=True)


def probe_video_delta(path, text=WATERMARK_TEXT, crf=18):
    """抽样 5 帧 + 一段短 H.264 预探，挑出最小可解码 delta（整片只会编码一次）。"""
    base = video_delta(int(probe_video(path).get("height") or 720))
    ffmpeg = find_ffmpeg()
    if np is None or not ffmpeg:
        return base
    frames = read_video_frames(path, VIDEO_PROBE_FRAMES)
    if not frames:
        return base
    for factor in (1.0, 1.6, 2.4):
        delta = base * factor
        marked = [embed_frame(frame, text=text, delta=delta) for frame in frames]
        survived = _h264_survives(ffmpeg, marked, crf, text)
        if survived is None or survived:
            return delta
    return base * 2.4


def mark_video(path, text=WATERMARK_TEXT, crf=18, keep_audio=True, verify=True):
    info = probe_video(path)
    height = int(info.get("height") or 720)
    marked_meta = mark_video_metadata(path, text)
    if not VIDEO_FRAME_MARK or height > VIDEO_FRAME_LIMIT:
        return marked_meta
    delta = probe_video_delta(path, text, crf=crf)
    if _mark_video_once(path, text=text, crf=crf, keep_audio=keep_audio, delta=delta):
        if not verify:
            return True
        result = decode_video(path, text)
        if result["dct"] or result["dwt"]:
            return True
    # 单次编码没验过时只再试一档更强 delta（有界，不做 3 遍盲扫），仍不行才回退到元数据水印。
    if _mark_video_once(path, text=text, crf=crf, keep_audio=keep_audio, delta=delta * 1.6):
        if not verify:
            return True
        result = decode_video(path, text)
        if result["dct"] or result["dwt"]:
            return True
    return bool(video_metadata(path))


def _mark_video_once(path, text=WATERMARK_TEXT, crf=18, keep_audio=True, delta=CELL_DELTA):
    if np is None:
        return False
    ffmpeg = find_ffmpeg()
    if not ffmpeg or not os.path.isfile(path):
        return False
    info = probe_video(path)
    width = int(info.get("width") or 0)
    height = int(info.get("height") or 0)
    fps = float(info.get("fps") or 30.0)
    if width <= 0 or height <= 0:
        return False
    frame_bytes = width * height * 3
    folder = os.path.dirname(os.path.abspath(path))
    suffix = os.path.splitext(path)[1] or ".mp4"
    handle, temp = tempfile.mkstemp(prefix="mmt_wm_", suffix=suffix, dir=folder)
    os.close(handle)
    os.remove(temp)
    read_cmd = [ffmpeg, "-v", "error", "-i", path, "-f", "rawvideo", "-pix_fmt", "rgb24", "-"]
    write_cmd = [ffmpeg, "-v", "error", "-y", "-f", "rawvideo", "-pix_fmt", "rgb24",
                 "-s", "%dx%d" % (width, height), "-r", "%.6f" % fps, "-i", "-"]
    if keep_audio:
        write_cmd += ["-i", path, "-map", "0:v:0", "-map", "1:a?", "-c:a", "copy"]
    write_cmd += ["-c:v", "libx264", "-preset", "veryfast", "-crf", str(int(crf)),
                  "-pix_fmt", "yuv420p", "-metadata", "comment=%s" % text,
                  "-metadata", "artist=%s" % text, temp]
    reader = subprocess.Popen(read_cmd, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    writer = subprocess.Popen(write_cmd, stdin=subprocess.PIPE, stderr=subprocess.DEVNULL)
    frames = 0
    try:
        while True:
            chunk = reader.stdout.read(frame_bytes)
            if not chunk or len(chunk) < frame_bytes:
                break
            frame = np.frombuffer(chunk, dtype=np.uint8).reshape(height, width, 3).astype(np.float64)
            marked = embed_frame(frame, text=text, delta=delta)
            writer.stdin.write(marked.astype(np.uint8).tobytes())
            frames += 1
        writer.stdin.close()
        writer.wait(timeout=1800)
        reader.wait(timeout=600)
    except Exception:
        for process in (reader, writer):
            try:
                process.kill()
            except Exception:
                pass
        if os.path.isfile(temp):
            os.remove(temp)
        return False
    if not frames or not os.path.isfile(temp) or os.path.getsize(temp) < 1024:
        if os.path.isfile(temp):
            os.remove(temp)
        return False
    try:
        os.replace(temp, path)
    except Exception:
        try:
            shutil.copyfile(temp, path)
            os.remove(temp)
        except Exception:
            return False
    return True


def read_video_frame(path):
    ffmpeg = find_ffmpeg()
    if not ffmpeg or not os.path.isfile(path):
        return None
    info = probe_video(path)
    width = int(info.get("width") or 0)
    height = int(info.get("height") or 0)
    if width <= 0 or height <= 0:
        return None
    command = [ffmpeg, "-v", "error", "-i", path, "-frames:v", "1", "-f", "rawvideo",
               "-pix_fmt", "rgb24", "-"]
    try:
        done = subprocess.run(command, capture_output=True, timeout=180)
    except Exception:
        return None
    data = done.stdout
    if len(data) < width * height * 3:
        return None
    return np.frombuffer(data[:width * height * 3], dtype=np.uint8).reshape(height, width, 3).astype(np.float64)


def video_metadata(path):
    ffprobe = find_ffprobe()
    if not ffprobe or not os.path.isfile(path):
        return ""
    command = [ffprobe, "-v", "error", "-show_entries", "format_tags=comment", "-of", "json", path]
    try:
        done = subprocess.run(command, capture_output=True, timeout=120)
        payload = json.loads(done.stdout.decode("utf-8", "ignore") or "{}")
    except Exception:
        return ""
    tags = (payload.get("format") or {}).get("tags") or {}
    return tags.get("comment") or ""


def sidecar_path(path):
    return path + ".mmt.sig"


def write_sidecar(path, text=WATERMARK_TEXT, note="ffmpeg missing"):
    payload = {"signature": text, "file": os.path.basename(path), "note": note,
               "size": os.path.getsize(path) if os.path.isfile(path) else 0}
    try:
        with open(sidecar_path(path), "w", encoding="utf-8") as handle:
            json.dump(payload, handle, ensure_ascii=False, indent=2)
        return True
    except Exception:
        return False




def video_delta(height):
    if height <= 480:
        return 8.0
    if height <= 800:
        return 5.0
    if height <= 1200:
        return 3.0
    return 2.0


def cell_size(shape):
    height, width = shape[0], shape[1]
    area = max(1, height * width)
    wanted = max(2.0, math.sqrt(area / 900.0))
    limit = max(CELL_MIN, min(width, height) // 48)
    return int(max(CELL_MIN, min(CELL_MAX, wanted, limit)))


def cell_pairs(shape):
    size = cell_size(shape)
    height, width = shape[0], shape[1]
    rows = max(1, height // size)
    cols = max(1, width // size)
    used = set()
    pairs = []
    for cy in range(rows):
        for cx in range(0, cols - 1, 2):
            pairs.append(((cy, cx), (cy, cx + 1)))
            used.add((cy, cx))
            used.add((cy, cx + 1))
    if len(pairs) < 64:
        for cy in range(0, rows - 1):
            for cx in range(cols):
                if (cy, cx) in used or (cy + 1, cx) in used:
                    continue
                pairs.append(((cy, cx), (cy + 1, cx)))
                used.add((cy, cx))
                used.add((cy + 1, cx))
    result = []
    for index, pair in enumerate(pairs):
        result.append((index % PAYLOAD_BITS, pair[0], pair[1]))
    return result


def _cell_slice(cell, size=None):
    size = size or CELL
    return (slice(cell[0] * size, cell[0] * size + size),
            slice(cell[1] * size, cell[1] * size + size))


FLAT_LIMIT = 6.0


def _pair_tables(shape):
    """与 cell_pairs 相同顺序的 numpy 索引表；不足以凑满 64 对时返回 None（退回逐对循环）。"""
    if np is None:
        return None
    size = cell_size(shape)
    height, width = shape[0], shape[1]
    rows = max(1, height // size)
    cols = max(1, width // size)
    starts = list(range(0, cols - 1, 2))
    count = rows * len(starts)
    if count < 64:
        return None
    first_y = np.repeat(np.arange(rows, dtype=np.int64), len(starts))
    first_x = np.tile(np.asarray(starts, dtype=np.int64), rows)
    index = np.arange(count, dtype=np.int64) % PAYLOAD_BITS
    return size, rows, cols, index, first_y, first_x


def _cell_stats(plane, size, rows, cols):
    cells = np.asarray(plane[:rows * size, :cols * size], dtype=np.float64).reshape(rows, size, cols, size)
    return cells, cells.mean(axis=(1, 3)), cells.std(axis=(1, 3))


def embed_blocks(luma, bits, delta=CELL_DELTA):
    tables = _pair_tables(luma.shape)
    if tables is None:
        return _py_embed_blocks(luma, bits, delta)
    size, rows, cols, index, first_y, first_x = tables
    index = np.arange(first_y.size, dtype=np.int64) % PAYLOAD_BITS
    cells, means, stds = _cell_stats(luma, size, rows, cols)
    out = np.array(luma, dtype=np.float64, copy=True)
    live = (stds[first_y, first_x] >= FLAT_LIMIT) & (stds[first_y, first_x + 1] >= FLAT_LIMIT)
    if not live.any():
        return out
    sign = np.where(np.asarray(bits, dtype=np.int64)[index] != 0, 1.0, -1.0)
    mean_a = means[first_y, first_x]
    mean_b = means[first_y, first_x + 1]
    middle = (mean_a + mean_b) * 0.5
    grid = np.zeros((rows, cols), dtype=np.float64)
    grid[first_y, first_x] = np.where(live, (middle + sign * delta) - mean_a, 0.0)
    grid[first_y, first_x + 1] = np.where(live, (middle - sign * delta) - mean_b, 0.0)
    out[:rows * size, :cols * size] = (
        cells + grid[:, None, :, None]).reshape(rows * size, cols * size)
    return out


def read_blocks(luma, bits_len=PAYLOAD_BITS, delta=CELL_DELTA):
    tables = _pair_tables(luma.shape)
    if tables is None:
        return _py_read_blocks(luma, bits_len, delta)
    size, rows, cols, index, first_y, first_x = tables
    index = np.arange(first_y.size, dtype=np.int64) % max(1, int(bits_len))
    _cells, means, stds = _cell_stats(luma, size, rows, cols)
    live = (stds[first_y, first_x] >= FLAT_LIMIT) & (stds[first_y, first_x + 1] >= FLAT_LIMIT)
    keep = live & (index < bits_len)
    ones = np.where(means[first_y, first_x] > means[first_y, first_x + 1], 1.0, 0.0)
    total = np.bincount(index[keep], minlength=bits_len).astype(np.int64)
    gained = np.rint(np.bincount(index[keep], weights=ones[keep], minlength=bits_len)).astype(np.int64)
    bits = []
    confidence = 0.0
    counted = 0
    for slot in range(bits_len):
        count = int(total[slot])
        if count == 0:
            bits.append(0)
            continue
        one = int(gained[slot])
        bits.append(1 if one * 2 >= count else 0)
        confidence += max(one, count - one) / count
        counted += 1
    return bits, (confidence / counted if counted else 0.0)


# ---------------------------------------------------------------------------
# 纯 Python 回退（numpy 缺失时使用；算法与 4.1.5 的逐块实现一致，只是慢）
# ---------------------------------------------------------------------------

def _py_shape(plane):
    return len(plane), (len(plane[0]) if len(plane) else 0)


def _py_map_nested(value, fn):
    if isinstance(value, (list, tuple)) or (hasattr(value, "__len__")
                                           and not isinstance(value, (str, bytes, bytearray))):
        return [_py_map_nested(item, fn) for item in value]
    return fn(value)


def _srgb_one(value):
    value = min(1.0, max(0.0, float(value)))
    if value <= 0.0031308:
        return value * 12.92
    return 1.055 * (value ** (1.0 / 2.4)) - 0.055


def _py_luma(image):
    height, width = _py_shape(image)
    out = []
    for y in range(height):
        row = image[y]
        line = []
        for x in range(width):
            pixel = row[x]
            if hasattr(pixel, "__len__") and not isinstance(pixel, (str, bytes, bytearray)):
                line.append(0.299 * float(pixel[0]) + 0.587 * float(pixel[1])
                            + 0.114 * float(pixel[2]))
            else:
                line.append(float(pixel))
        out.append(line)
    return out


def _py_dct2(block):
    n = DCT_SIZE
    half = [[sum(DCT[u][x] * block[x][y] for x in range(n)) for y in range(n)] for u in range(n)]
    return [[sum(half[u][y] * DCT[v][y] for y in range(n)) for v in range(n)] for u in range(n)]


def _py_idct2(coeffs):
    n = DCT_SIZE
    half = [[sum(DCT[u][x] * coeffs[u][v] for u in range(n)) for v in range(n)] for x in range(n)]
    return [[sum(half[x][v] * DCT[v][y] for v in range(n)) for y in range(n)] for x in range(n)]


def _py_vote(votes, bits_len):
    bits, confidence = [], []
    for i in range(bits_len):
        one = zero = 0
        for c in range(GRID * GRID):
            if c % bits_len == i:
                one += int(votes[c][1])
                zero += int(votes[c][0])
        total = one + zero
        bits.append(1 if one >= zero else 0)
        confidence.append(max(one, zero) / total if total else 0.0)
    return bits, (sum(confidence) / len(confidence) if confidence else 0.0)


def _py_embed_dct(luma, bits, step=DCT_STEP):
    height, width = _py_shape(luma)
    out = [list(row) for row in luma]
    usable_h = height - height % DCT_SIZE
    usable_w = width - width % DCT_SIZE
    if usable_h <= 0 or usable_w <= 0:
        return out
    bit_of_cell = _bits_of_cells(bits)
    for by in range(0, usable_h, DCT_SIZE):
        for bx in range(0, usable_w, DCT_SIZE):
            coeffs = _py_dct2([out[by + i][bx:bx + DCT_SIZE] for i in range(DCT_SIZE)])
            bit = bit_of_cell[_cell_of_block(by, bx, height, width)]
            changed = False
            for u, v in MID_FREQ:
                new = _qim_put(coeffs[u][v], bit, step)
                if new != coeffs[u][v]:
                    coeffs[u][v] = new
                    changed = True
            if changed:
                block = _py_idct2(coeffs)
                for i in range(DCT_SIZE):
                    row = out[by + i]
                    for j in range(DCT_SIZE):
                        row[bx + j] = min(255.0, max(0.0, block[i][j]))
    return out


def _py_read_dct(luma, bits_len=PAYLOAD_BITS, step=DCT_STEP):
    height, width = _py_shape(luma)
    usable_h = height - height % DCT_SIZE
    usable_w = width - width % DCT_SIZE
    if usable_h <= 0 or usable_w <= 0:
        return None, 0.0
    votes = [[0, 0] for _ in range(GRID * GRID)]
    for by in range(0, usable_h, DCT_SIZE):
        for bx in range(0, usable_w, DCT_SIZE):
            coeffs = _py_dct2([luma[by + i][bx:bx + DCT_SIZE] for i in range(DCT_SIZE)])
            cell = _cell_of_block(by, bx, height, width)
            for u, v in MID_FREQ:
                votes[cell][_qim_get(coeffs[u][v], step)] += 1
    return _py_vote(votes, bits_len)


def _py_put_mean(block, bit, step):
    count = DWT_BLOCK * DWT_BLOCK
    mean = sum(sum(row) for row in block) / count
    index = int(round(mean / step))
    if index % 2 != bit:
        index += 1
    target = index * step
    delta = target - mean
    if abs(delta) < step * 0.35:
        target = mean + (step * 0.6 if target >= mean else -step * 0.6)
        delta = target - mean
    return [[min(255.0, max(0.0, value + delta)) for value in row] for row in block]


def _py_embed_dwt(plane, bits, step=DWT_STEP):
    height, width = _py_shape(plane)
    size = DWT_BLOCK
    out = [list(row) for row in plane]
    usable_h = height - height % size
    usable_w = width - width % size
    if usable_h <= 0 or usable_w <= 0:
        return out
    bit_of_cell = _bits_of_cells(bits)
    for by in range(0, usable_h, size):
        for bx in range(0, usable_w, size):
            cell = _cell_of_block(by, bx, height, width)
            block = [out[by + i][bx:bx + size] for i in range(size)]
            put = _py_put_mean(block, int(bit_of_cell[cell]), step)
            for i in range(size):
                out[by + i][bx:bx + size] = put[i]
    return out


def _py_read_dwt(plane, bits_len=PAYLOAD_BITS, step=DWT_STEP):
    height, width = _py_shape(plane)
    size = DWT_BLOCK
    usable_h = height - height % size
    usable_w = width - width % size
    if usable_h <= 0 or usable_w <= 0:
        return None, 0.0
    votes = [[0, 0] for _ in range(GRID * GRID)]
    for by in range(0, usable_h, size):
        for bx in range(0, usable_w, size):
            total = 0.0
            for i in range(size):
                for j in range(size):
                    total += plane[by + i][bx + j]
            mean = total / (size * size)
            votes[_cell_of_block(by, bx, height, width)][int(round(mean / step)) % 2] += 1
    return _py_vote(votes, bits_len)


def _py_embed_dwt_repaired(plane, bits, step=DWT_STEP, passes=3):
    best = _py_embed_dwt(plane, bits, step=step)
    for _ in range(max(1, passes)):
        quantised = [[float(round(value)) for value in row] for row in best]
        read, _conf = _py_read_dwt(quantised, step=step)
        if read is not None and read == bits:
            return best
        height, width = _py_shape(quantised)
        size = DWT_BLOCK
        usable_h = height - height % size
        usable_w = width - width % size
        bit_of_cell = _bits_of_cells(bits)
        refreshed = [list(row) for row in quantised]
        for by in range(0, usable_h, size):
            for bx in range(0, usable_w, size):
                want = int(bit_of_cell[_cell_of_block(by, bx, height, width)])
                block = [refreshed[by + i][bx:bx + size] for i in range(size)]
                mean = sum(sum(row) for row in block) / (size * size)
                if int(round(mean / step)) % 2 != want:
                    put = _py_put_mean(block, want, step)
                    for i in range(size):
                        refreshed[by + i][bx:bx + size] = put[i]
        best = refreshed
    return best


def _py_repair(work, quantise, bits, step, passes=PASSES):
    height, width = _py_shape(work)
    usable_h = height - height % DCT_SIZE
    usable_w = width - width % DCT_SIZE
    bit_of_cell = _bits_of_cells(bits)
    best = work
    for _ in range(max(1, passes)):
        current = quantise(best)
        read, _conf = _py_read_dct(current, step=step)
        if read is not None and read == bits:
            return best
        refreshed = [list(row) for row in current]
        for by in range(0, usable_h, DCT_SIZE):
            for bx in range(0, usable_w, DCT_SIZE):
                coeffs = _py_dct2([current[by + i][bx:bx + DCT_SIZE] for i in range(DCT_SIZE)])
                want = bit_of_cell[_cell_of_block(by, bx, height, width)]
                touched = False
                for u, v in MID_FREQ:
                    if _qim_get(coeffs[u][v], step) != want:
                        coeffs[u][v] = _qim_put(
                            coeffs[u][v] + (step * 0.5 if want else -step * 0.5), want, step)
                        touched = True
                if touched:
                    block = _py_idct2(coeffs)
                    for i in range(DCT_SIZE):
                        for j in range(DCT_SIZE):
                            refreshed[by + i][bx + j] = min(255.0, max(0.0, block[i][j]))
        best = refreshed
    return best


def _py_embed_rgb(rgb, text=WATERMARK_TEXT, step=DCT_STEP):
    work = _py_luma(rgb)
    bits = payload_bits(text)
    candidate = _py_embed_dwt_repaired(_py_embed_dct(work, bits, step=step), bits)
    base = [[[float(value) for value in pixel] for pixel in row] for row in rgb]

    def quantise(plane):
        grid = []
        for y in range(len(plane)):
            line = []
            for x in range(len(plane[0])):
                delta = plane[y][x] - work[y][x]
                pixel = base[y][x]
                red = int(min(255.0, max(0.0, pixel[0] + delta)))
                green = int(min(255.0, max(0.0, pixel[1] + delta)))
                blue = int(min(255.0, max(0.0, pixel[2] + delta)))
                line.append(0.299 * red + 0.587 * green + 0.114 * blue)
            grid.append(line)
        return grid

    candidate = _py_repair(candidate, quantise, bits, step)
    candidate = _py_embed_dwt_repaired(candidate, bits)
    out = []
    for y in range(len(work)):
        line = []
        for x in range(len(work[0])):
            delta = candidate[y][x] - work[y][x]
            pixel = base[y][x]
            line.append([int(min(255.0, max(0.0, pixel[c] + delta))) for c in range(3)])
        out.append(line)
    return out


def _py_read_pixels(pixels, text=WATERMARK_TEXT):
    if pixels and isinstance(pixels[0], (list, tuple)) and pixels[0] \
            and isinstance(pixels[0][0], (list, tuple)):
        return read_rgb([[[float(value) * 255.0 for value in pixel[:3]] for pixel in row]
                         for row in pixels], text)
    return read_rgb(_py_map_nested(pixels, lambda value: float(value) * 255.0), text)


def _py_cells(plane, cell, size):
    y0, x0 = cell[0] * size, cell[1] * size
    return [plane[y0 + i][x0:x0 + size] for i in range(size)]


def _py_write_cell(plane, cell, size, block):
    y0, x0 = cell[0] * size, cell[1] * size
    for i in range(size):
        plane[y0 + i][x0:x0 + size] = block[i]


def _py_mean_std(block):
    values = [value for row in block for value in row]
    count = len(values)
    mean = sum(values) / count
    variance = sum((value - mean) ** 2 for value in values) / count
    return mean, math.sqrt(variance)


def _py_embed_blocks(luma, bits, delta=CELL_DELTA):
    shape = _py_shape(luma)
    out = [list(row) for row in luma]
    size = cell_size(shape)
    for index, first, second in cell_pairs(shape):
        block_a = _py_cells(out, first, size)
        block_b = _py_cells(out, second, size)
        mean_a, std_a = _py_mean_std(block_a)
        mean_b, std_b = _py_mean_std(block_b)
        if std_a < FLAT_LIMIT or std_b < FLAT_LIMIT:
            continue
        sign = 1.0 if bits[index] else -1.0
        middle = (mean_a + mean_b) * 0.5
        shift_a = (middle + sign * delta) - mean_a
        shift_b = (middle - sign * delta) - mean_b
        _py_write_cell(out, first, size, [[value + shift_a for value in row] for row in block_a])
        _py_write_cell(out, second, size, [[value + shift_b for value in row] for row in block_b])
    return out


def _py_read_blocks(luma, bits_len=PAYLOAD_BITS, delta=CELL_DELTA):
    shape = _py_shape(luma)
    votes = [[] for _ in range(bits_len)]
    size = cell_size(shape)
    for index, first, second in cell_pairs(shape):
        if index >= bits_len:
            continue
        means = []
        flat = False
        for cell in (first, second):
            mean, std = _py_mean_std(_py_cells(luma, cell, size))
            if std < FLAT_LIMIT:
                flat = True
            means.append(mean)
        if flat:
            continue
        votes[index].append(1 if means[0] > means[1] else 0)
    bits = []
    confidence = 0.0
    counted = 0
    for index in range(bits_len):
        bucket = votes[index]
        if not bucket:
            bits.append(0)
            continue
        ones = sum(bucket)
        bits.append(1 if ones * 2 >= len(bucket) else 0)
        confidence += max(ones, len(bucket) - ones) / len(bucket)
        counted += 1
    return bits, (confidence / counted if counted else 0.0)


def _py_embed_frame(rgb, text=WATERMARK_TEXT, delta=CELL_DELTA):
    luma = _py_luma(rgb)
    marked = _py_embed_blocks(luma, payload_bits(text), delta)
    out = []
    for y in range(len(luma)):
        line = []
        for x in range(len(luma[0])):
            shift = marked[y][x] - luma[y][x]
            pixel = rgb[y][x]
            line.append([min(255.0, max(0.0, float(pixel[c]) + shift)) for c in range(3)])
        out.append(line)
    return out
