# Frame Preflight

A small command-line utility for checking Blender-style numbered PNG sequences before encoding. It reads files without changing them and works on any local render folder, without Blender, FFmpeg, a network connection or third-party Python packages.

## Quick start

Requires Python 3.10 or newer. On Windows, use `py -3` instead of `python` if needed.

```sh
python frame_preflight.py ./frames --prefix Shot- --start 1 --end 240 --size 1920x1080
```

It checks filenames such as `Shot-0001.png` and `Shot-0240.png`. The frame interval is inclusive. The literal prefix matches exactly; the PNG extension is case-insensitive. It scans one folder, not nested folders, and skips symlinks. A blank prefix matches bare numbered filenames.

The report covers missing ranges, duplicate frame numbers (including differently padded numbers), unreadable or structurally truncated PNGs, and inconsistent or unexpected resolutions. Frames outside the requested interval are listed for reference but do not fail the check.

Use `--crc` to read and verify the checksum of every PNG chunk. The default verifies the header checksum and checks chunk boundaries without reading full payloads. Neither mode decodes pixels: a checksum-valid compressed stream may still fail to decode. This tool also does not flag visually identical frames under different numbers, diagnose color management, repair files, or check EXR.

```sh
python frame_preflight.py ./frames --prefix Shot- --start 1 --end 240 --crc --json
```

Exit codes: `0` passes; `1` means the sequence needs attention; `2` means invalid arguments or an unreadable folder. JSON output uses the same codes; errors in the command itself use stderr.

## Development

```sh
python -m unittest discover -s tests -v
```

Tests generate their own tiny PNGs; do not commit production footage. See [CONTRIBUTING.md](CONTRIBUTING.md). Code is licensed under [Apache-2.0](LICENSE).

## Tiếng Việt

Công cụ kiểm tra chuỗi ảnh PNG trước khi ghép video: phát hiện thiếu số khung, trùng số, sai kích thước và tệp ghi dở. Không thay đổi ảnh gốc. Có thể dùng `--json` để đưa kết quả vào quy trình render, và `--crc` để kiểm tra sâu hơn.
