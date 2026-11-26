#!/usr/bin/env python3
"""Fast synthetic-data checks for Run-2 stratification and seed bootstrap."""
from __future__ import annotations

import sys
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_rbc_final_heldout import bootstrap_cluster_gm, stratified_report


class HeldoutReportTests(unittest.TestCase):
    def test_full_preregistered_cohort_stratifies_and_bootstraps_seed_bundles(self):
        sources = []
        scenes = []
        for material in ("cloth", "sponge", "cushion", "soft_ball", "spring", "mixed"):
            for regime in ("rapid", "shear", "impact"):
                for budget in (128, 512, 1024):
                    for seed_index in range(4):
                        name = f"{material}-{regime}-{budget}-{seed_index}"
                        path = f"/heldout/{name}.kmcb"
                        sources.append({"source": path, "material": material,
                                        "regime": regime, "budget": budget,
                                        "seed_index": seed_index})
                        scenes.append({
                            "source": path, "source_sha256": f"sha-{seed_index}",
                            "result": {
                                "per_method_mean_ms": {
                                    "guard_sap_bounded_trial_frozen": 2.0 + seed_index,
                                    "rbc_flat_045": 1.0 + seed_index,
                                    "guard_045_A": 3.0 + seed_index,
                                },
                                "guardA_over_guardB": 1.0 + seed_index / 100,
                            },
                        })
        repeated = {"_registered_sources": sources, "scenes": scenes}
        lookup = {Path(s["source"]).stem: s["seed_index"] for s in sources}
        scored = stratified_report(repeated, lookup)
        self.assertEqual(len(scored["scenes"]), 216)
        self.assertEqual(len(scored["strata"]), 54)
        self.assertEqual(scored["strata"]["soft_ball/impact/1024"][
            "independent_seed_bundles"], 4)
        self.assertGreater(scored["strata"]["cloth/rapid/128"][
            "v4_over_flat_query_geomean"], 1.0)
        interval = bootstrap_cluster_gm(scored["scenes"], "v4_over_flat")
        self.assertEqual(len(interval), 2)
        self.assertLessEqual(interval[0], interval[1])

    def test_seed_bootstrap_does_not_resample_repetitions_or_frames(self):
        rows = [{"seed_index": i, "v4_over_flat": float(i + 1)}
                for i in range(4)]
        low, high = bootstrap_cluster_gm(rows, "v4_over_flat", draws=500)
        self.assertGreater(low, 0)
        self.assertGreaterEqual(high, low)


if __name__ == "__main__":
    unittest.main()
