import json
from pathlib import Path
import struct
import subprocess
import sys
import tempfile
import unittest
import zlib

import frame_preflight as fp


def chunk(name, payload):
    return (struct.pack(">I", len(payload)) + name + payload
            + struct.pack(">I", zlib.crc32(name + payload)))


def png(w=2, h=2):
    return (fp.PNG + chunk(b"IHDR", struct.pack(">IIBBBBB", w, h, 8, 2, 0, 0, 0))
            + chunk(b"IDAT", zlib.compress(bytes(h * (1 + 3 * w)))) + chunk(b"IEND", b""))


class PreflightTests(unittest.TestCase):
    def setUp(self):
        t = tempfile.TemporaryDirectory()
        self.addCleanup(t.cleanup)
        self.path = Path(t.name)
        self.script = Path(fp.__file__).resolve()

    def put(self, filename, data=None):
        (self.path / filename).write_bytes(png() if data is None else data)

    def check(self, **overrides):
        args = dict(prefix="Shot-", start=1, end=3, expected=(2, 2), crc=True)
        return fp.scan(self.path, **(args | overrides))

    def test_good(self):
        for i in range(1, 4):
            self.put(f"Shot-{i:04}.png")
        self.put("Other-0002.png", b"not PNG")
        self.assertTrue(self.check()["ok"])

    def test_missing_ranges(self):
        self.put("Shot-2.png")
        result = self.check(end=10)
        self.assertEqual(result["missing_ranges"], [[1, 1], [3, 10]])
        self.assertEqual(result["missing_count"], 9)

    def test_empty_huge_range_does_not_expand(self):
        self.assertEqual(self.check(end=1_000_000_000)["missing_ranges"], [[1, 1_000_000_000]])

    def test_duplicate_padding_and_extension(self):
        self.put("Shot-01.png")
        self.put("Shot-0001.PNG")
        result = self.check(end=1)
        self.assertEqual(result["duplicates"]["1"], ["Shot-0001.PNG", "Shot-01.png"])
        self.assertFalse(result["ok"])

    def test_wrong_size_and_mixed(self):
        self.put("Shot-01.png")
        self.put("Shot-02.png", png(2, 3))
        result = self.check(end=2)
        self.assertEqual(result["unexpected_resolution"], {"Shot-02.png": "2x3"})
        self.assertTrue(result["mixed_resolutions"])
        self.assertFalse(self.check(end=2, expected=None)["ok"])

    def test_truncated_is_invalid_without_full_crc(self):
        self.put("Shot-01.png", png()[:-2])
        self.assertIn("Shot-01.png", self.check(end=1, crc=False)["invalid_png"])

    def test_crc_detects_damage_in_idat(self):
        data = bytearray(png())
        data[42] ^= 1
        self.put("Shot-01.png", data)
        self.assertTrue(self.check(end=1, crc=False)["ok"])
        self.assertIn("CRC mismatch", self.check(end=1)["invalid_png"]["Shot-01.png"])

    def test_invalid_magic(self):
        self.put("Shot-01.png", b"not a valid PNG" * 5)
        self.assertEqual(self.check(end=1)["invalid_png"]["Shot-01.png"], "not a PNG")

    def test_invalid_header_crc_detected_by_default(self):
        data = bytearray(png())
        data[32] ^= 1
        self.put("Shot-01.png", data)
        self.assertIn("CRC mismatch in IHDR", self.check(end=1, crc=False)["invalid_png"]["Shot-01.png"])

    def test_outside_range_is_reported_but_not_an_error(self):
        self.put("Shot-00.png", b"ignored")
        self.put("Shot-01.png")
        self.put("Shot-11.png", b"ignored")
        self.assertEqual(self.check(end=1)["outside_range"], [0, 11])
        self.assertTrue(self.check(end=1)["ok"])

    def cli(self, *args):
        return subprocess.run([sys.executable, str(self.script), str(self.path),
                               "--prefix", "Shot-", "--start", "1", "--end", "1", *args],
                              capture_output=True, text=True, check=False)

    def test_cli_exit_codes_and_json(self):
        fail = self.cli("--json")
        self.assertEqual(fail.returncode, 1)
        self.assertEqual(json.loads(fail.stdout)["missing_count"], 1)
        self.put("Shot-01.png")
        ok = self.cli("--json", "--size", "2x2", "--crc")
        self.assertEqual(ok.returncode, 0)
        self.assertTrue(json.loads(ok.stdout)["ok"])
        bad = self.cli("--size", "0x0")
        self.assertEqual(bad.returncode, 2)


if __name__ == "__main__":
    unittest.main()
