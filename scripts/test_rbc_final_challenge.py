#!/usr/bin/env python3
"""Synthetic NPZ-only test for the Run-5 cloth conversion contract."""
from __future__ import annotations

import hashlib
import struct
import sys
import tempfile
import unittest
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_rbc_final_challenge import BOX, HEADER, convert_npz, selected_frames


class ClothTransformerConversionTests(unittest.TestCase):
    def test_fixed_uniform_frame_selection_spans_trajectory(self):
        frames = selected_frames(240)
        self.assertEqual(len(frames), 60)
        self.assertEqual(frames[0], 0)
        self.assertEqual(frames[-1], 239)
        self.assertEqual(len(set(frames)), 60)

    def test_converts_cloth_triangles_only_and_verifies_npz_sha(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            npz = root / "sample.npz"
            output = root / "scene.kmcb"
            traj = np.zeros((60, 4, 3), dtype=np.float32)
            traj[:, 1, 0] = np.arange(60, dtype=np.float32)
            traj[:, 2, 1] = 2.0
            traj[:, 3, 2] = -1.0
            triangles = np.asarray([[0, 1, 2], [1, 2, 3]], dtype=np.int32)
            # A deliberately distant collider proves the converter does not
            # incorporate the collision_* arrays into the source stream.
            collision_vertices = np.full((60, 3, 3), 1e6, dtype=np.float32)
            np.savez(npz, traj=traj, triangles=triangles,
                     collision_vertices=collision_vertices)
            expected = hashlib.sha256(npz.read_bytes()).hexdigest()
            receipt = convert_npz(
                npz, output,
                {"path": "fixture/sample.npz", "scenario": "fixture"}, expected)
            self.assertEqual(receipt["source_npz_sha256"], expected)
            self.assertEqual(receipt["triangle_count"], 2)
            self.assertEqual(len(receipt["selected_frame_indices"]), 60)
            with output.open("rb") as stream:
                header = HEADER.unpack(stream.read(HEADER.size))
                self.assertEqual(header[0], b"KYOTOM01")
                self.assertEqual(header[1:3], (2, 60))
                first = BOX.unpack(stream.read(BOX.size))
                self.assertEqual(first, (0.0, 0.0, 0.0, 0.0, 2.0, 0.0))
                second = BOX.unpack(stream.read(BOX.size))
                self.assertEqual(second, (0.0, 0.0, -1.0, 0.0, 2.0, 0.0))


if __name__ == "__main__":
    unittest.main()
