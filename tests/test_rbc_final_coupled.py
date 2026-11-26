from __future__ import annotations

import sys
import csv
import tempfile
import unittest
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "scripts"))

import run_rbc_final_coupled as study  # noqa: E402


class Run03PlanTests(unittest.TestCase):
    def test_preregistered_seed_pairs_are_crossed_with_all_three_scenarios(self):
        plan = study.make_plan(ROOT, Path(sys.executable), ROOT / "unused-output", 48)
        self.assertEqual(plan["scenarios"], ["free", "pull", "fold"])
        self.assertEqual(len(plan["seed_pairs"]), 3)
        self.assertEqual(len(plan["trials"]), 9)
        self.assertEqual(len({t["trial_id"] for t in plan["trials"]}), 9)
        self.assertEqual({t["scenario"] for t in plan["trials"]},
                         {"free", "pull", "fold"})
        self.assertEqual(plan["strict_audit"]["strict_audit"], 1)
        self.assertEqual(plan["timing"]["strict_audit"], 0)

    def test_audit_timing_parity_checks_contacts_and_physical_diagnostics(self):
        row = {field: "0" for field in study.INTEGER_PARITY_FIELDS}
        row.update({field: "1.0" for field in study.FLOAT_PARITY_FIELDS})
        self.assertEqual(study.check_parity({(0, "rbc_flat"): row},
                                            {(0, "rbc_flat"): dict(row)}
                                            )["rows_compared"], 1)
        mismatched = dict(row)
        mismatched["self_contacts"] = "1"
        with self.assertRaisesRegex(ValueError, "self_contacts"):
            study.check_parity({(0, "rbc_flat"): row},
                               {(0, "rbc_flat"): mismatched})

    def test_timing_summary_excludes_warmup_and_reports_contact_coverage(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            trial = {"trial_id": "free-g1-t2", "scenario": "free",
                     "geometry_seed": 1, "topology_seed": 2}
            trial_dir = root / "timing" / trial["trial_id"]
            trial_dir.mkdir(parents=True)
            path = trial_dir / "NATIVE_COUPLED.csv"
            fields = ("frame", "policy", "step_ms", "broad_ms", "narrow_ms",
                      "self_contacts", "sphere_contacts")
            with path.open("w", newline="", encoding="utf-8") as stream:
                writer = csv.DictWriter(stream, fieldnames=fields)
                writer.writeheader()
                for frame in range(10):
                    for policy in study.POLICIES:
                        writer.writerow({"frame": frame, "policy": policy,
                                         "step_ms": frame + 1,
                                         "broad_ms": frame + 2,
                                         "narrow_ms": frame + 3,
                                         "self_contacts": int(frame >= 8),
                                         "sphere_contacts": 0})
            plan = {"frames": 10, "trials": [trial]}
            result = study.summarize_timing(root, plan)
            self.assertEqual(result["warmup_frames_excluded"], 8)
            self.assertEqual(result["per_trial"][0]["policy_timing_ms"]
                             ["sap_rebuild"]["step_ms"],
                             {"mean": 9.5, "p95": 10.0})
            self.assertEqual(result["contact_rich_reporting"]["contact_rich_trial_count"], 1)

    def test_launcher_passes_new_mesh_directory_to_fake_native_and_finishes(self):
        with tempfile.TemporaryDirectory() as temporary:
            root = Path(temporary)
            fake = root / "fake_solver.py"
            fake.write_text("""#!/usr/bin/env python3
import csv, json, sys
from pathlib import Path
csv_path, frames, scenario, geo, topo, strict, mesh = sys.argv[1:]
mesh = Path(mesh)
assert not mesh.exists(), 'launcher pre-created native-owned mesh directory'
mesh.mkdir()
policies = ('sap_rebuild','global_guard','frozen_v4','rbc_indexed','rbc_flat')
fields = ('frame','policy','scenario','geometry_seed','topology_seed','strict_audit',
          'execution_slot','step_ms','broad_ms','narrow_ms','candidate_pairs',
          'precise_tests','self_contacts','sphere_contacts','self_crossings',
          'velocity_clamps','max_stretch','max_position_diff_sap','oracle_misses',
          'oracle_checked','geometric_self_intersections')
with open(csv_path,'w',newline='') as stream:
    writer=csv.DictWriter(stream,fieldnames=fields); writer.writeheader()
    for policy in policies:
        with (mesh/(policy+'.jsonl')).open('w') as output:
            output.write(json.dumps({'type':'mesh_header','policy':policy,'scenario':scenario,
                'geometry_seed':int(geo),'topology_seed':int(topo),'triangles':[],
                'triangle_sheets':[],'initial_positions':[[0,0,0]]})+'\\n')
            for frame in range(int(frames)):
                output.write(json.dumps({'type':'frame','policy':policy,'scenario':scenario,
                    'geometry_seed':int(geo),'topology_seed':int(topo),'frame':frame,
                    'positions':[[0,0,0]],'spheres':[], 'metrics':{
                    'self_contacts':0,'sphere_contacts':0,'self_crossings':0,
                    'geometric_self_intersections':0}})+'\\n')
with open(csv_path,'a',newline='') as stream:
    writer=csv.DictWriter(stream,fieldnames=fields)
    for frame in range(int(frames)):
        for slot, policy in enumerate(policies):
            writer.writerow({'frame':frame,'policy':policy,'scenario':scenario,
                'geometry_seed':geo,'topology_seed':topo,'strict_audit':strict,
                'execution_slot':slot,'step_ms':1,'broad_ms':0.2,'narrow_ms':0.3,
                'candidate_pairs':0,'precise_tests':0,'self_contacts':0,
                'sphere_contacts':0,'self_crossings':0,'velocity_clamps':0,
                'max_stretch':1,'max_position_diff_sap':0,'oracle_misses':0,
                'oracle_checked':int(strict == '1' and policy in ('rbc_indexed','rbc_flat')),
                'geometric_self_intersections':0})
""", encoding="utf-8")
            fake.chmod(fake.stat().st_mode | 0o111)
            output = root / "run03"
            result = study.execute(fake, output, 16, False)
            self.assertEqual(result["strict_and_timing_trial_count"], 18)
            self.assertEqual(len(result["strict_timing_parity"]), 9)
            self.assertEqual(result["timing_summary"]["warmup_frames_excluded"], 8)
            self.assertTrue((output / "RUN03_RESULTS.md").is_file())


if __name__ == "__main__":
    unittest.main()
