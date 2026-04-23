# KFBF File Format Specification

## Overview

`KFBF` appears to be a fluorescence-oriented container related to the `KFB` family, but it is not a drop-in match for the brightfield `KFB` layout. This document summarizes the binary structure observed in the sample `2026-01-28_14_52_43.kfbf` and the parser logic implemented in this repository.

The key difference is that `KFBF` stores per-tile fluorescence data as multiple independent grayscale JPEG payloads, one payload per channel, rather than a single RGB JPEG tile.

## High-Level Layout

```
KFBF File Layout:
┌──────────────────────────────┐
│ File Header                  │  0x00 - 0x5B
├──────────────────────────────┤
│ KFFL Metadata Block          │  starts at 0x60
├──────────────────────────────┤
│ Embedded JPEG Payloads       │  associated images + tile channel JPEGs
├──────────────────────────────┤
│ Optional / unknown sections  │
├──────────────────────────────┤
│ Tile Index Table             │  64 bytes × tile_count
└──────────────────────────────┘
```

In the observed sample:

- Magic: `KFBF`
- Compression tag: `JPEG`
- Tile count: `3034`
- Base dimensions: `12023 x 12235`
- Nominal scan scale: `40`
- Tile size: `256`
- Channel count: `7`

## File Header

The `KFBF` header is still 0x5C bytes long and remains little-endian, but several offsets point to `KFBF`-specific blocks rather than the classic `KFB` macro/label/preview layout.

### Header Structure

| Offset | Size | Type       | Name                 | Notes |
|--------|------|------------|----------------------|-------|
| 0x00   | 4    | bytes      | Marker               | Observed value `f1 01 ee ee` |
| 0x04   | 4    | char[4]    | Magic                | `KFBF` |
| 0x08   | 4    | uint32_le  | Unknown              | Observed `0` |
| 0x0C   | 4    | bytes      | Unknown              | Observed `66 66 06 40` |
| 0x10   | 4    | uint32_le  | TileCount            | Total tile records across all pyramid levels |
| 0x14   | 4    | uint32_le  | BaseHeight           | Full-resolution image height |
| 0x18   | 4    | uint32_le  | BaseWidth            | Full-resolution image width |
| 0x1C   | 4    | uint32_le  | ScanScale            | Objective / nominal scan magnification |
| 0x20   | 4    | char[4]    | Compression          | Observed `JPEG` |
| 0x24   | 4    | uint32_le  | Unknown              | Observed `0` |
| 0x28   | 4    | uint32_le  | MetadataBlockLength? | Observed `88000`; spans the early metadata region |
| 0x2C   | 8    | int64_le   | ScanTime?            | Likely acquisition timestamp |
| 0x34   | 4    | uint32_le  | FirstImageOffset     | First embedded image-like block after metadata |
| 0x38   | 8    | uint64_le  | PreviewLikeOffset    | Observed block start marker `f1 03 ee ee` |
| 0x44   | 8    | uint64_le  | TileIndexOffset      | Start of the 64-byte tile index table |
| 0x4C   | 4    | float32_le | Unknown              | Observed `0.25252524...` |
| 0x58   | 4    | uint32_le  | TileSize             | Observed `256` |

## KFFL Metadata Block

At offset `0x60`, the sample contains a metadata block beginning with:

```text
0c 00 00 00 1d 00 00 00 0f 00 00 00 4b 46 46 4c
```

This decodes to a `KFFL` block with a series of key-length-value entries. The parser currently relies on these entries:

| Key | Type       | Meaning in observed sample |
|-----|------------|----------------------------|
| `0x4B` | uint32_le | Channel count (`7`) |
| `0x4D` | uint64_le | Offset of channel name table |
| `0x4E` | uint64_le | Offset of next metadata table; used to infer channel-name stride |

### Channel Names

The sample stores channel names as fixed-width strings. In the observed file, the names are:

1. `DAPI`
2. `480`
3. `520`
4. `570`
5. `620`
6. `650`
7. `690`

The name table stride is `40` bytes in the observed sample. That stride is inferred from the distance between the offsets stored under keys `0x4D` and `0x4E`.

## Block Markers

`KFBF` uses explicit start/end markers around several record types:

| Marker | Meaning in observed sample |
|--------|----------------------------|
| `f1 01 ee ee` / `ff 01 ee ee` | File header wrapper |
| `f1 02 ee ee` / `ff 02 ee ee` | JPEG-backed image block |
| `f1 03 ee ee` / `ff 03 ee ee` | Another JPEG-backed image block |
| `f1 04 ee ee` / `ff 04 ee ee` | Tile index record |

The `f1 02` and `f1 03` records appear early in the file and wrap standalone JPEG-backed images. The repository exporter does not depend on them for fluorescence reconstruction.

## JPEG Image Blocks

The sample contains early JPEG blocks with this observed pattern:

### `f1 02 ee ee` / `ff 02 ee ee`

| Offset | Size | Type      | Notes |
|--------|------|-----------|-------|
| 0x00   | 4    | bytes     | Start marker |
| 0x04   | 4    | uint32_le | Unknown |
| 0x08   | 4    | uint32_le | Height |
| 0x0C   | 4    | uint32_le | Width |
| 0x10   | 4    | uint32_le | Unknown |
| 0x14   | 4    | uint32_le | JPEG length |
| 0x18   | 28   | bytes     | Unknown / padding |
| 0x34   | ...  | bytes     | JPEG payload |
| ...    | 4    | bytes     | End marker |

The sample contains two such blocks. One decodes to a JPEG image of size `1764 x 820`.

### `f1 03 ee ee` / `ff 03 ee ee`

This block has the same observed structure as `f1 02`, with a different marker id. In the sample it decodes to a JPEG image of size `900 x 880`.

## Tile Index Table

The tile index table starts at the header's `TileIndexOffset`. Each record is exactly 64 bytes and is wrapped by `f1 04 ee ee` and `ff 04 ee ee`.

### Tile Record Structure

| Offset | Size | Type       | Name               | Notes |
|--------|------|------------|--------------------|-------|
| 0x00   | 4    | bytes      | StartMarker        | `f1 04 ee ee` |
| 0x04   | 4    | uint32_le  | PosX               | Tile origin X in level coordinates |
| 0x08   | 4    | uint32_le  | PosY               | Tile origin Y in level coordinates |
| 0x0C   | 4    | uint32_le  | TileWidth          | Tile width |
| 0x10   | 4    | uint32_le  | TileHeight         | Tile height |
| 0x14   | 4    | float32_le | Scale              | Pyramid scale for this record |
| 0x18   | 8    | bytes      | Unknown            | Observed `0` |
| 0x20   | 4    | uint32_le  | PayloadHint        | Often close to JPEG size, but not used directly by exporter |
| 0x24   | 8    | uint64_le  | ChannelOffsetsPtr  | Points to `uint64[channel_count]` |
| 0x2C   | 8    | uint64_le  | ChannelLengthsPtr  | Points to `uint64[channel_count]` |
| 0x34   | 8    | bytes      | Unknown            | Observed `0` |
| 0x3C   | 4    | bytes      | EndMarker          | `ff 04 ee ee` |

### Observed Pyramid Levels

The sample contains 15 levels:

`0.00244140625, 0.0048828125, 0.009765625, 0.01953125, 0.0390625, 0.078125, 0.15625, 0.3125, 0.625, 1.25, 2.5, 5.0, 10.0, 20.0, 40.0`

The highest-resolution level is `40.0`, which contains `2256` tiles and reconstructs the full image extent `12023 x 12235`.

## Per-Tile Channel Tables

Unlike classic `KFB`, a `KFBF` tile record does not directly point to one compressed tile payload. Instead, it points to two tables:

- `ChannelOffsetsPtr`: `uint64[channel_count]`
- `ChannelLengthsPtr`: `uint64[channel_count]`

For the sample's first full-resolution tile, these tables contain seven offsets and seven lengths, one per fluorescence channel.

### Example

For a representative tile at `(0, 0)` on the `40.0` level:

- Offsets: `150750, 806118, 1580155, 2409478, 3088086, 3757387, 4539432`
- Lengths: `2285, 2167, 2715, 2149, 2304, 2436, 3896`

Each referenced payload starts with a valid JPEG header `ff d8 ff e0 ... JFIF`.

## Tile Payload Encoding

Each channel payload decodes as:

- JPEG
- 8-bit grayscale
- PIL mode `L`
- Typical tile size `256 x 256`

Edge tiles may be smaller, and the tile record's `TileWidth` / `TileHeight` fields define the valid region to paste into the output canvas.

## Reconstruction Strategy

The repository exporter reconstructs a `CYX` image stack using the following logic:

1. Parse the `KFBF` header.
2. Parse the `KFFL` metadata block.
3. Read channel names and channel count.
4. Parse the tile index table.
5. Select one pyramid level, defaulting to the highest scale.
6. For each tile:
   - Read channel offset and length tables.
   - Decode each grayscale JPEG.
   - Paste into the output canvas at `(x, y)`.
7. Write the final stack as OME-TIFF with channel metadata.

## Validation Checklist

### Format Validation

1. Verify `KFBF` magic at offset `0x04`.
2. Verify the tile index offset is within file bounds.
3. Verify each tile record starts with `f1 04 ee ee` and ends with `ff 04 ee ee`.
4. Verify per-channel payloads begin with a JPEG signature.

### Reconstruction Validation

1. Confirm the channel count matches the number of per-tile offsets and lengths.
2. Confirm the highest-resolution tile extents match the nominal image size.
3. Decode representative tiles from multiple pyramid levels.
4. Confirm the exported TIFF contains the expected `CYX` shape and channel labels.

## Limitations

- This specification is based on one observed `KFBF` variant.
- Several header fields remain unidentified.
- The semantics of `f1 02` and `f1 03` image blocks are still provisional.
- The exporter currently writes one pyramid level, not a multiscale OME-TIFF pyramid.

## References

- Repository parser: `extract_kfbf_to_ome_tiff.py`
- Related brightfield reference: OpenSlide KFB vendor implementation
- JPEG specification: ITU-T T.81

---

*This specification reflects reverse engineering of the observed `KFBF` sample and should be treated as a working document, not a vendor-authoritative format description.*
