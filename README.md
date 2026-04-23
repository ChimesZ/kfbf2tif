# KFBF Fluorescence Export

This repository contains a reverse-engineered parser for `KFBF` fluorescence slide files and a command-line exporter that converts one pyramid level into a multi-channel OME-TIFF image.

## What It Does

The current implementation:

- Parses the `KFBF` file header.
- Reads the embedded `KFFL` metadata block.
- Extracts channel names from the metadata section.
- Reconstructs tiled fluorescence images from per-channel JPEG tile payloads.
- Exports the selected pyramid level as a multi-channel `OME-TIFF`.

The sample file analyzed so far contains 7 channels:

- `DAPI`
- `480`
- `520`
- `570`
- `620`
- `650`
- `690`

## Files

- `extract_kfbf_to_ome_tiff.py`: Main parser and exporter.
- `KFB_FORMAT_SPEC.md`: Notes about the related `KFB` format used as a structural reference.

## Requirements

- Python 3.10+
- `numpy`
- `Pillow`
- `tifffile`

## Usage

Export the highest-resolution level by default:

```bash
python3 extract_kfbf_to_ome_tiff.py path/to/input.kfbf
```

Write to a specific output file:

```bash
python3 extract_kfbf_to_ome_tiff.py path/to/input.kfbf -o output.ome.tif
```

Export a specific pyramid scale:

```bash
python3 extract_kfbf_to_ome_tiff.py path/to/input.kfbf --scale 40.0
```

## Output

The exporter writes an OME-TIFF with:

- Axis order `CYX`
- One page per fluorescence channel
- Channel names embedded in OME metadata
- `uint8` pixel type

## Notes

- The parser is based on reverse engineering of one observed `KFBF` variant.
- Channel layout and metadata offsets may differ in other files.
- The exporter currently writes a single pyramid level, not a full multiscale TIFF pyramid.
