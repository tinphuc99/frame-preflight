"""Audit numbered PNG render frames before encoding. No third-party dependencies."""
from __future__ import annotations

import argparse
from collections import defaultdict
import json
from pathlib import Path
import re
import struct
import sys
import zlib

VERSION = "0.1.0"
PNG = b"\x89PNG\r\n\x1a\n"
U32 = struct.Struct(">I")
MAX_FRAME = 2_147_483_647
FRAME = re.compile(r"([0-9]{1,10})\.png$", re.IGNORECASE)


class BadPNG(ValueError):
    pass


def take(f, count):
    data = f.read(count)
    if len(data) != count:
        raise BadPNG("unexpected end of file")
    return data


def png_size(path: Path, crc: bool) -> tuple[int, int]:
    with path.open("rb") as f:
        if take(f, 8) != PNG:
            raise BadPNG("not a PNG")
        if U32.unpack(take(f, 4))[0] != 13 or take(f, 4) != b"IHDR":
            raise BadPNG("missing or malformed IHDR")
        header = take(f, 13)
        width, height, depth, kind, compression, filters, interlace = struct.unpack(">IIBBBBB", header)
        depths = {0: (1, 2, 4, 8, 16), 2: (8, 16), 3: (1, 2, 4, 8), 4: (8, 16), 6: (8, 16)}
        if not (0 < width <= MAX_FRAME and 0 < height <= MAX_FRAME and depth in depths.get(kind, ())
                and compression == 0 and filters == 0 and interlace in (0, 1)):
            raise BadPNG("invalid IHDR fields")
        header_crc = U32.unpack(take(f, 4))[0]
        if zlib.crc32(header, zlib.crc32(b"IHDR")) != header_crc:
            raise BadPNG("CRC mismatch in IHDR")
        # Traverse the whole stream to detect truncated writes. With --crc,
        # read payloads in bounded chunks rather than allocating chunk length.
        stream_end = f.seek(0, 2)
        f.seek(33)
        has_data = False
        while f.tell() < stream_end:
            length = U32.unpack(take(f, 4))[0]
            name = take(f, 4)
            if length > MAX_FRAME or f.tell() + length + 4 > stream_end:
                raise BadPNG("truncated or oversized chunk")
            if name == b"IHDR":
                raise BadPNG("duplicate IHDR")
            has_data |= name == b"IDAT" and length > 0
            if crc:
                computed = zlib.crc32(name)
                remaining = length
                while remaining:
                    block = take(f, min(remaining, 65_536))
                    computed = zlib.crc32(block, computed)
                    remaining -= len(block)
                if U32.unpack(take(f, 4))[0] != computed:
                    raise BadPNG(f"CRC mismatch in {name.decode('ascii', errors='replace')}")
            else:
                f.seek(length + 4, 1)
            if name == b"IEND":
                if length or not has_data or f.tell() != stream_end:
                    raise BadPNG("invalid IEND or missing image data")
                return width, height
        raise BadPNG("missing IEND")


def scan(folder: Path, prefix: str, start: int, end: int, expected, crc: bool) -> dict:
    files = defaultdict(list)
    for f in sorted(folder.iterdir(), key=lambda p: p.name):
        if not f.name.startswith(prefix) or f.is_symlink() or not f.is_file():
            continue
        match = FRAME.fullmatch(f.name[len(prefix):])
        if match and int(match[1]) <= MAX_FRAME:
            files[int(match[1])].append(f)
    in_range = sorted(i for i in files if start <= i <= end)
    cursor = start
    missing = []
    for n in in_range:
        if n > cursor:
            missing.append([cursor, n - 1])
        cursor = n + 1
    if cursor <= end:
        missing.append([cursor, end])

    duplicates = {str(i): [p.name for p in files[i]] for i in in_range if len(files[i]) > 1}
    corrupt, wrong = {}, {}
    sizes = defaultdict(int)
    for i in in_range:
        for p in files[i]:
            try:
                got = png_size(p, crc)
            except (OSError, BadPNG) as e:
                corrupt[p.name] = e.strerror if isinstance(e, OSError) else str(e)
                continue
            dimensions = f"{got[0]}x{got[1]}"
            sizes[dimensions] += 1
            if expected and got != expected:
                wrong[p.name] = dimensions

    mixed = len(sizes) > 1
    return dict(ok=not (missing or duplicates or corrupt or wrong or mixed),
                range=[start, end], present=len(in_range),
                missing_count=sum(b-a+1 for a, b in missing), missing_ranges=missing,
                duplicates=duplicates, invalid_png=corrupt, unexpected_resolution=wrong,
                resolution_counts=dict(sizes), mixed_resolutions=mixed,
                outside_range=sorted(i for i in files if not start <= i <= end))


def dimension(value: str) -> tuple[int, int]:
    if not re.fullmatch(r"[1-9][0-9]{0,9}[xX][1-9][0-9]{0,9}", value):
        raise argparse.ArgumentTypeError("expected WIDTHxHEIGHT, e.g. 1920x1080")
    w, h = map(int, value.lower().split("x"))
    if max(w, h) > MAX_FRAME:
        raise argparse.ArgumentTypeError("dimension too large")
    return w, h


def main(argv=None) -> int:
    cli = argparse.ArgumentParser(description=__doc__)
    cli.add_argument("--version", action="version", version=VERSION)
    cli.add_argument("folder", type=Path)
    cli.add_argument("--prefix", required=True, help="literal prefix before frame digits")
    cli.add_argument("--start", type=int, required=True, help="first frame (inclusive)")
    cli.add_argument("--end", type=int, required=True, help="last frame (inclusive)")
    cli.add_argument("--size", type=dimension)
    cli.add_argument("--crc", action="store_true", help="also verify every PNG chunk checksum")
    cli.add_argument("--json", action="store_true", help="emit one JSON object")
    args = cli.parse_args(argv)
    if not (0 <= args.start <= args.end <= MAX_FRAME):
        cli.error(f"range must satisfy 0 <= start <= end <= {MAX_FRAME}")
    try:
        report = scan(args.folder, args.prefix, args.start, args.end, args.size, args.crc)
    except OSError as e:
        cli.error(str(e))
    if args.json:
        print(json.dumps(report, ensure_ascii=True, indent=2))
    else:
        print(f"{'PASS' if report['ok'] else 'FAIL'}: {report['present']} frame numbers found; "
              f"{report['missing_count']} missing")
        for key, value in report.items():
            if key not in {"ok", "present", "missing_count"} and value:
                print(f"{key}: {json.dumps(value, ensure_ascii=True)}")
    return 0 if report["ok"] else 1


if __name__ == "__main__":
    sys.exit(main())
