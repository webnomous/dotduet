import copy
import json
from pathlib import Path
import unittest

from firmware.assembler import Program, encode
from firmware.programs import firmware
from bench import ROOT, config
from panel import decode, pieces, packet, row_text, WireError


class ProtocolTests(unittest.TestCase):
    def test_fixed_point_format(self):
        self.assertEqual(pieces("5.07"), "00507")
        self.assertEqual(packet("131.75", 0xAB, 2), 0xab213175)
        for invalid in ("", "1", "5.7", "5.000", "-1.20", "1000.00", " 5.00", "3,00", "5e-02"):
            with self.assertRaises(ValueError):
                pieces(invalid)

    def test_external_dot_order(self):
        self.assertEqual(row_text([0, 60, 1, 9, 1, 50, 27, 17]), "131.75")
        self.assertEqual(row_text([0, 60, 25, 9, 1, 50, 27, 17]), "431.75")

    def test_unrepresentable_instructions(self):
        for item in [("addi", 1, 0, 20), ("addi", 1, 0, 2048), ("slli", 1, 0, 32),
                     ("slli", 1, 0, -1), ("jal", 0, 0, 0), ("add", 32, 1, 1)]:
            with self.assertRaises(ValueError):
                encode(*item, 0, {})
        p = Program()
        p.label("foo")
        with self.assertRaises(ValueError):
            p.label("foo")
        with self.assertRaises(ValueError):
            config([1] * 9)

    def test_opcodes_and_bounds(self):
        for core in firmware():
            image, _ = core.compile()
            self.assertTrue(0 < len(image) <= 3840)
            for off in range(0, len(image), 4):
                word = int.from_bytes(image[off:off + 4], "little")
                self.assertIn(word & 127, (0x13, 0x33, 0x63))
                if word & 127 == 0x13:
                    self.assertNotEqual((word >> 20) & 31, 20)

    def test_archive(self):
        cases = json.loads((ROOT / "examples/traces.json").read_text(encoding="utf8"))
        self.assertGreaterEqual(len(cases), 6)
        for case in cases:
            cap = decode(case["edges"])
            self.assertEqual(cap.frames, case["frames"])
            self.assertEqual(cap.pending, case["pending"])
            self.assertEqual(cap.error, case["error"])
            self.assertEqual(cap.rejects, case["rejects"])
            self.assertEqual([[f["a"], f["b"]] for f in cap.frames], case["expect"])

    def test_adversarial_decoding(self):
        cases = json.loads((ROOT / "examples/traces.json").read_text(encoding="utf8"))
        original = cases[0]["edges"]
        index = next(i for i, (_, pins) in enumerate(original) if pins & 4)
        for k, replacement in [
                (index, []),                                      # missing rising edge
                (index, [[original[index][0] + 1, 4]]),         # distorted clock
                (index, [[original[index][0], 5]]),             # data and clock rise together
                (index, [[original[index][0], 8]]),             # premature latch
                (index, [[original[index][0], 12]])]:           # latch overlaps clock
            corrupt = copy.deepcopy(original)
            corrupt[k:k+1] = replacement
            with self.assertRaises(WireError):
                decode(corrupt)
        with self.assertRaises(WireError):
            decode(original[:-1])


if __name__ == "__main__":
    unittest.main()
