#!/usr/bin/env python3

from __future__ import annotations

import argparse
import io
import math
import struct
from collections import defaultdict
from dataclasses import dataclass
from pathlib import Path
from typing import BinaryIO

import numpy as np
import tifffile
from PIL import Image


START_MARKERS = {
    2: b"\xF1\x02\xEE\xEE",
    3: b"\xF1\x03\xEE\xEE",
    4: b"\xF1\x04\xEE\xEE",
}
END_MARKERS = {
    2: b"\xFF\x02\xEE\xEE",
    3: b"\xFF\x03\xEE\xEE",
    4: b"\xFF\x04\xEE\xEE",
}


@dataclass(frozen=True)
class TileRecord:
    x: int
    y: int
    width: int
    height: int
    scale: float
    payload_hint: int
    offsets_table_offset: int
    lengths_table_offset: int


@dataclass(frozen=True)
class ParsedKFBF:
    path: Path
    tile_count: int
    nominal_height: int
    nominal_width: int
    scan_scale: int
    compression: str
    tiles_index_offset: int
    tile_size: int
    channel_names: list[str]
    level_tiles: dict[float, list[TileRecord]]

    @property
    def base_scale(self) -> float:
        return max(self.level_tiles)

    @property
    def base_tiles(self) -> list[TileRecord]:
        return self.level_tiles[self.base_scale]

    @property
    def width(self) -> int:
        return max(tile.x + tile.width for tile in self.base_tiles)

    @property
    def height(self) -> int:
        return max(tile.y + tile.height for tile in self.base_tiles)


def read_u32(data: bytes, offset: int) -> int:
    return struct.unpack_from("<I", data, offset)[0]


def read_u64(data: bytes, offset: int) -> int:
    return struct.unpack_from("<Q", data, offset)[0]


def parse_cstring_block(raw: bytes, count: int, stride: int) -> list[str]:
    values = []
    for index in range(count):
        chunk = raw[index * stride : (index + 1) * stride]
        text = chunk.split(b"\x00", 1)[0].decode("utf-8", errors="ignore").strip()
        values.append(text)
    return values


def parse_kffl_metadata(handle: BinaryIO, block_offset: int, block_length: int) -> dict[int, bytes]:
    handle.seek(block_offset)
    block = handle.read(block_length)
    if len(block) != block_length:
        raise ValueError("KFFL block is truncated")

    if block[12:16] != b"KFFL":
        raise ValueError("KFFL block not found where expected")

    pos = 12
    magic_length = read_u32(block, 8)
    pos += magic_length
    entries: dict[int, bytes] = {}
    while pos + 8 <= len(block):
        key = read_u32(block, pos)
        size = read_u32(block, pos + 4)
        pos += 8
        if pos + size > len(block):
            break
        entries[key] = block[pos : pos + size]
        pos += size
    return entries


def parse_channel_names(handle: BinaryIO, metadata: dict[int, bytes]) -> list[str]:
    if 0x4B not in metadata:
        return []

    channel_count = struct.unpack("<I", metadata[0x4B])[0]
    names_offset = struct.unpack("<Q", metadata.get(0x4D, b"\x00" * 8))[0]
    if not names_offset:
        return [f"CH{index + 1:02d}" for index in range(channel_count)]

    next_block_offset = struct.unpack("<Q", metadata.get(0x4E, b"\x00" * 8))[0]
    stride = 40
    if next_block_offset and next_block_offset > names_offset:
        stride = (next_block_offset - names_offset) // channel_count
    handle.seek(names_offset)
    raw = handle.read(channel_count * stride)
    names = parse_cstring_block(raw, channel_count, stride)
    return [name or f"CH{index + 1:02d}" for index, name in enumerate(names)]


def parse_tile_index(handle: BinaryIO, index_offset: int, tile_count: int) -> dict[float, list[TileRecord]]:
    level_tiles: dict[float, list[TileRecord]] = defaultdict(list)
    handle.seek(index_offset)
    for record_index in range(tile_count):
        record = handle.read(64)
        if len(record) != 64:
            raise ValueError(f"tile record {record_index} is truncated")
        if record[:4] != START_MARKERS[4] or record[60:64] != END_MARKERS[4]:
            raise ValueError(f"tile record {record_index} has unexpected markers")

        scale = struct.unpack("<f", record[20:24])[0]
        level_tiles[scale].append(
            TileRecord(
                x=read_u32(record, 4),
                y=read_u32(record, 8),
                width=read_u32(record, 12),
                height=read_u32(record, 16),
                scale=scale,
                payload_hint=read_u32(record, 32),
                offsets_table_offset=read_u64(record, 36),
                lengths_table_offset=read_u64(record, 44),
            )
        )
    return dict(level_tiles)


def parse_kfbf(path: Path) -> ParsedKFBF:
    with path.open("rb") as handle:
        header = handle.read(0x5C)
        if len(header) < 0x5C:
            raise ValueError("file is too small to be a KFBF")
        if header[4:8] != b"KFBF":
            raise ValueError("missing KFBF magic at offset 0x04")

        tile_count = read_u32(header, 0x10)
        nominal_height = read_u32(header, 0x14)
        nominal_width = read_u32(header, 0x18)
        scan_scale = read_u32(header, 0x1C)
        compression = header[0x20:0x24].decode("ascii", errors="ignore").strip("\x00")
        first_associated_offset = read_u32(header, 0x34)
        tiles_index_offset = read_u64(header, 0x44)
        tile_size = read_u32(header, 0x58)

        metadata = parse_kffl_metadata(handle, 0x60, first_associated_offset - 0x60)
        channel_names = parse_channel_names(handle, metadata)
        level_tiles = parse_tile_index(handle, tiles_index_offset, tile_count)

    return ParsedKFBF(
        path=path,
        tile_count=tile_count,
        nominal_height=nominal_height,
        nominal_width=nominal_width,
        scan_scale=scan_scale,
        compression=compression,
        tiles_index_offset=tiles_index_offset,
        tile_size=tile_size,
        channel_names=channel_names,
        level_tiles=level_tiles,
    )


def read_u64_list(handle: BinaryIO, offset: int, count: int) -> list[int]:
    handle.seek(offset)
    return [struct.unpack("<Q", handle.read(8))[0] for _ in range(count)]


def decode_tile_channel(handle: BinaryIO, offset: int, length: int) -> np.ndarray:
    handle.seek(offset)
    payload = handle.read(length)
    with Image.open(io.BytesIO(payload)) as image:
        array = np.asarray(image.convert("L"))
    return array


def build_level_image(parsed: ParsedKFBF, scale: float, output_path: Path) -> None:
    tiles = parsed.level_tiles[scale]
    width = max(tile.x + tile.width for tile in tiles)
    height = max(tile.y + tile.height for tile in tiles)

    first_tile = tiles[0]
    with parsed.path.open("rb") as handle:
        sample_offsets = read_u64_list(handle, first_tile.offsets_table_offset, len(parsed.channel_names))
        sample_lengths = read_u64_list(handle, first_tile.lengths_table_offset, len(parsed.channel_names))
        channel_count = sum(length > 0 for length in sample_lengths)
        if channel_count != len(parsed.channel_names):
            raise ValueError(
                f"channel table length mismatch: metadata has {len(parsed.channel_names)}, tile has {channel_count}"
            )

        image = tifffile.memmap(
            output_path,
            shape=(channel_count, height, width),
            dtype=np.uint8,
            bigtiff=True,
            ome=True,
            metadata={"axes": "CYX", "Channel": {"Name": parsed.channel_names}},
        )
        image[:] = 0

        total_tiles = len(tiles)
        for index, tile in enumerate(tiles, start=1):
            offsets = read_u64_list(handle, tile.offsets_table_offset, channel_count)
            lengths = read_u64_list(handle, tile.lengths_table_offset, channel_count)
            for channel_index, (offset, length) in enumerate(zip(offsets, lengths)):
                if not length:
                    continue
                tile_pixels = decode_tile_channel(handle, offset, length)
                image[channel_index, tile.y : tile.y + tile.height, tile.x : tile.x + tile.width] = tile_pixels[
                    : tile.height, : tile.width
                ]
            if index % 100 == 0 or index == total_tiles:
                print(f"assembled {index}/{total_tiles} tiles", flush=True)
        image.flush()


def choose_scale(parsed: ParsedKFBF, requested: float | None) -> float:
    if requested is None:
        return parsed.base_scale
    scales = sorted(parsed.level_tiles)
    for scale in scales:
        if math.isclose(scale, requested, rel_tol=0, abs_tol=1e-6):
            return scale
    raise ValueError(f"requested scale {requested} not found; available scales: {', '.join(map(str, scales))}")


def default_output_path(input_path: Path) -> Path:
    return input_path.with_suffix(".ome.tif")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="Parse a KFBF fluorescence slide and export one pyramid level as a multi-channel OME-TIFF."
    )
    parser.add_argument("input", type=Path, help="Path to the .kfbf file")
    parser.add_argument("-o", "--output", type=Path, help="Output OME-TIFF path")
    parser.add_argument(
        "--scale",
        type=float,
        help="Pyramid scale to export. Defaults to the highest scale present in the file.",
    )
    args = parser.parse_args()

    parsed = parse_kfbf(args.input)
    scale = choose_scale(parsed, args.scale)
    output_path = args.output or default_output_path(args.input)

    print(f"input: {parsed.path}")
    print(f"tile_count: {parsed.tile_count}")
    print(f"scan_scale: {parsed.scan_scale}x")
    print(f"compression: {parsed.compression}")
    print(f"channels: {', '.join(parsed.channel_names)}")
    print(f"available_scales: {', '.join(map(str, sorted(parsed.level_tiles)))}")
    print(f"export_scale: {scale}")

    tiles = parsed.level_tiles[scale]
    width = max(tile.x + tile.width for tile in tiles)
    height = max(tile.y + tile.height for tile in tiles)
    print(f"export_size: {width}x{height}")
    print(f"output: {output_path}")

    build_level_image(parsed, scale, output_path)


if __name__ == "__main__":
    main()
