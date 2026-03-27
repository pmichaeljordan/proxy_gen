#!/usr/bin/env python3
"""
360 Video Proxy Generator
Watches a folder for stitched equirectangular videos and auto-generates
low-res proxies suitable for Premiere Pro editing.

Usage:
    python proxy_generator.py /path/to/stitched/videos
    python proxy_generator.py /path/to/stitched/videos --proxy-dir /path/to/proxies
    python proxy_generator.py /path/to/stitched/videos --watch
"""

import argparse
import os
import subprocess
import sys
import time
import hashlib
from pathlib import Path

# --- Configuration ---
PROXY_WIDTH = 1920
PROXY_HEIGHT = 960
PROXY_CODEC = "libx264"
PROXY_CRF = 23          # quality: lower = better, 23 is a good balance
PROXY_PRESET = "fast"    # encoding speed vs compression
PROXY_SUFFIX = "_proxy"
PROXY_EXT = ".mp4"
SOURCE_EXTENSIONS = {".mp4", ".mov", ".avi", ".mkv", ".mxf"}
WATCH_INTERVAL = 10      # seconds between folder scans in watch mode


def get_video_info(filepath):
    """Get basic video info via ffprobe."""
    cmd = [
        "ffprobe", "-v", "quiet",
        "-print_format", "json",
        "-show_streams", "-show_format",
        str(filepath)
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=30)
        if result.returncode == 0:
            import json
            return json.loads(result.stdout)
    except Exception:
        pass
    return None


def get_duration(filepath):
    """Get video duration in seconds via ffprobe."""
    cmd = [
        "ffprobe", "-v", "quiet",
        "-show_entries", "format=duration",
        "-of", "csv=p=0",
        str(filepath)
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        if result.returncode == 0:
            return float(result.stdout.strip())
    except Exception:
        pass
    return None


def format_time(seconds):
    """Format seconds into HH:MM:SS."""
    h = int(seconds // 3600)
    m = int((seconds % 3600) // 60)
    s = int(seconds % 60)
    return f"{h:02d}:{m:02d}:{s:02d}"


def generate_proxy(source_path, proxy_path):
    """Generate a proxy file using FFmpeg with a progress bar."""
    proxy_path.parent.mkdir(parents=True, exist_ok=True)

    duration = get_duration(source_path)

    # Build FFmpeg command with progress output
    cmd = [
        "ffmpeg",
        "-i", str(source_path),
        "-vf", f"scale={PROXY_WIDTH}:{PROXY_HEIGHT}",
        "-c:v", PROXY_CODEC,
        "-crf", str(PROXY_CRF),
        "-preset", PROXY_PRESET,
        "-c:a", "aac",
        "-b:a", "128k",
        "-movflags", "+faststart",
        "-map_metadata", "0",
        "-progress", "pipe:1",   # machine-readable progress to stdout
        "-nostats",              # suppress default stats on stderr
        "-y",
        str(proxy_path)
    ]

    print(f"  Generating proxy: {proxy_path.name}")
    print(f"  Resolution: {PROXY_WIDTH}x{PROXY_HEIGHT}")
    if duration:
        print(f"  Source duration: {format_time(duration)}")
    print()

    try:
        proc = subprocess.Popen(
            cmd, stdout=subprocess.PIPE, stderr=subprocess.PIPE,
            text=True, bufsize=1
        )

        bar_width = 40
        current_time = 0

        for line in proc.stdout:
            line = line.strip()
            # Parse "out_time_us=MICROSECONDS" from progress output
            if line.startswith("out_time_us="):
                try:
                    us = int(line.split("=")[1])
                    current_time = us / 1_000_000
                except (ValueError, IndexError):
                    continue

                if duration and duration > 0:
                    pct = min(current_time / duration, 1.0)
                    filled = int(bar_width * pct)
                    bar = "█" * filled + "░" * (bar_width - filled)
                    elapsed_str = format_time(current_time)
                    total_str = format_time(duration)
                    sys.stdout.write(
                        f"\r  [{bar}] {pct * 100:5.1f}%  {elapsed_str}/{total_str}"
                    )
                    sys.stdout.flush()

        proc.wait(timeout=3600)

        # Final line clear
        if duration:
            sys.stdout.write(
                f"\r  [{'█' * bar_width}] 100.0%  {format_time(duration)}/{format_time(duration)}\n"
            )
            sys.stdout.flush()

        if proc.returncode == 0:
            src_size = source_path.stat().st_size / (1024 * 1024)
            prx_size = proxy_path.stat().st_size / (1024 * 1024)
            ratio = src_size / prx_size if prx_size > 0 else 0
            print(f"  Done! {src_size:.0f} MB -> {prx_size:.0f} MB ({ratio:.1f}x smaller)\n")
            return True
        else:
            stderr = proc.stderr.read()
            print(f"  ERROR: FFmpeg failed:\n{stderr[-500:]}\n")
            return False
    except subprocess.TimeoutExpired:
        proc.kill()
        print("\n  ERROR: FFmpeg timed out (>1 hour)\n")
        return False


def get_proxy_path(source_path, proxy_dir):
    """Determine the proxy output path for a given source file."""
    stem = source_path.stem + PROXY_SUFFIX
    return proxy_dir / (stem + PROXY_EXT)


def find_sources(source_dir):
    """Find all video files in the source directory."""
    sources = []
    for f in sorted(source_dir.iterdir()):
        if f.is_file() and f.suffix.lower() in SOURCE_EXTENSIONS:
            # Skip files that are already proxies
            if PROXY_SUFFIX in f.stem:
                continue
            sources.append(f)
    return sources


def file_is_valid_mp4(filepath):
    """Check if an MP4 file is complete by verifying ffprobe can read it."""
    cmd = [
        "ffprobe", "-v", "error",
        "-select_streams", "v:0",
        "-show_entries", "format=duration",
        "-of", "csv=p=0",
        str(filepath)
    ]
    try:
        result = subprocess.run(cmd, capture_output=True, text=True, timeout=15)
        return result.returncode == 0 and result.stdout.strip() != ""
    except Exception:
        return False


def process_folder(source_dir, proxy_dir):
    """Scan folder and generate proxies for any new source videos."""
    sources = find_sources(source_dir)

    if not sources:
        print("No source videos found.\n")
        return 0

    generated = 0
    skipped = 0
    waiting = 0

    for source in sources:
        proxy_path = get_proxy_path(source, proxy_dir)

        if proxy_path.exists():
            # Skip if proxy is newer than source
            if proxy_path.stat().st_mtime >= source.stat().st_mtime:
                skipped += 1
                continue

        print(f"[{generated + skipped + waiting + 1}/{len(sources)}] {source.name}")

        if not file_is_valid_mp4(source):
            print(f"  Not a valid/complete MP4 yet, will retry next scan.\n")
            waiting += 1
            continue

        if generate_proxy(source, proxy_path):
            generated += 1
        else:
            print(f"  Skipping {source.name} due to error.\n")

    print(f"\nSummary: {generated} proxies generated, {skipped} already up to date, "
          f"{waiting} incomplete, "
          f"{len(sources) - generated - skipped - waiting} errors")
    return generated


def watch_folder(source_dir, proxy_dir):
    """Continuously watch folder for new videos and generate proxies."""
    print(f"Watching {source_dir} for new videos (Ctrl+C to stop)...\n")

    while True:
        try:
            process_folder(source_dir, proxy_dir)
            time.sleep(WATCH_INTERVAL)
        except KeyboardInterrupt:
            print("\nStopped watching.")
            break


def main():
    parser = argparse.ArgumentParser(
        description="Generate proxy files for 360 video editing in Premiere Pro"
    )
    parser.add_argument(
        "source_dir",
        help="Folder containing stitched equirectangular videos"
    )
    parser.add_argument(
        "--proxy-dir",
        help="Output folder for proxies (default: <source_dir>/proxies)",
        default=None
    )
    parser.add_argument(
        "--watch", "-w",
        action="store_true",
        help="Continuously watch for new files"
    )
    parser.add_argument(
        "--width",
        type=int, default=1920,
        help="Proxy width in pixels (default: 1920)"
    )
    parser.add_argument(
        "--height",
        type=int, default=960,
        help="Proxy height in pixels (default: 960)"
    )
    parser.add_argument(
        "--crf",
        type=int, default=23,
        help="FFmpeg CRF quality value, lower=better (default: 23)"
    )

    args = parser.parse_args()

    # Apply overrides to module-level config
    global PROXY_WIDTH, PROXY_HEIGHT, PROXY_CRF
    PROXY_WIDTH = args.width
    PROXY_HEIGHT = args.height
    PROXY_CRF = args.crf

    source_dir = Path(args.source_dir).resolve()
    if not source_dir.is_dir():
        print(f"Error: {source_dir} is not a valid directory")
        sys.exit(1)

    proxy_dir = Path(args.proxy_dir).resolve() if args.proxy_dir else source_dir / "proxies"

    print("=" * 60)
    print("360 Video Proxy Generator")
    print("=" * 60)
    print(f"  Source folder:  {source_dir}")
    print(f"  Proxy folder:   {proxy_dir}")
    print(f"  Proxy res:      {PROXY_WIDTH}x{PROXY_HEIGHT}")
    print(f"  CRF:            {PROXY_CRF}")
    print(f"  Mode:           {'Watch' if args.watch else 'One-shot'}")
    print("=" * 60 + "\n")

    proxy_dir.mkdir(parents=True, exist_ok=True)

    if args.watch:
        watch_folder(source_dir, proxy_dir)
    else:
        process_folder(source_dir, proxy_dir)


if __name__ == "__main__":
    main()