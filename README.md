# 360 Video Proxy Generator

Watches a folder of stitched equirectangular 360 videos and automatically generates low-resolution proxy files for editing in Premiere Pro (or any NLE that supports proxy workflows).

## Requirements

- Python 3.6+
- [FFmpeg](https://ffmpeg.org/) (both `ffmpeg` and `ffprobe` must be in your `PATH`)

## Usage

```bash
# Process a folder once
python proxy_generator.py /path/to/stitched/videos

# Specify a custom output folder for proxies
python proxy_generator.py /path/to/stitched/videos --proxy-dir /path/to/proxies

# Watch mode — continuously scans for new files every 10 seconds
python proxy_generator.py /path/to/stitched/videos --watch
```

## What it does

1. Scans the source folder for video files (`.mp4`, `.mov`, `.avi`, `.mkv`, `.mxf`)
2. Skips files that already have an up-to-date proxy
3. Verifies each source file is complete/readable before encoding (useful when files are still being written to disk)
4. Transcodes each video to a 1920×960 H.264 MP4 with a real-time progress bar
5. Outputs proxies to `<source_dir>/proxies/` (or a custom path) with a `_proxy` suffix
6. Prints a summary of how many proxies were generated, skipped, or failed

In **watch mode** (`--watch`), the script loops indefinitely, re-scanning every 10 seconds and picking up any new files that appear — useful when clips are still being transferred or stitched.

## Default proxy settings

| Setting | Default | Notes |
|---|---|---|
| Resolution | 1920×960 | 2:1 aspect ratio for equirectangular 360 |
| Codec | H.264 (`libx264`) | Widely compatible |
| CRF | 23 | Lower = better quality, larger file |
| Preset | `fast` | Encoding speed vs. compression trade-off |
| Audio | AAC 128k | |

## Options

| Flag | Default | Description |
|---|---|---|
| `source_dir` | *(required)* | Folder containing source videos |
| `--proxy-dir` | `<source_dir>/proxies` | Output folder for proxy files |
| `--watch` / `-w` | off | Enable continuous watch mode |
| `--width` | `1920` | Proxy width in pixels |
| `--height` | `960` | Proxy height in pixels |
| `--crf` | `23` | FFmpeg CRF quality value (lower = better) |

## Output

Proxies are named `<original_filename>_proxy.mp4` and placed in the proxy folder. Premiere Pro can be pointed at this folder via its proxy ingestion or attach workflow.
