#!/usr/bin/env python3
"""Capture the preregistered Run 4 native geometry cases and preserve failures."""

import argparse
import csv
import hashlib
import importlib.util
import json
import os
from pathlib import Path
import subprocess


# Flat start with driven motion, prepared nonoverlapping comparison, and
# intentionally intersecting control. Keep the control in the evidence set.
CASES = ("fold_over", "rounded_fold_relax", "prefold_relax")
GEOMETRY_SEED = 173201
TOPOLOGY_SEED = 197207
FRAMES = 80
SUBDIVISIONS = 8


def sha256(path):
    with path.open("rb") as stream:
        return hashlib.file_digest(stream, "sha256").hexdigest()


def run(solver, output):
    from audit_rbc_subframe_geometry import audit
    from build_rbc_physics_viewer import make
    from render_rbc_physics_studio import render, source_data

    output.mkdir(parents=True, exist_ok=False)
    receipt = {
        "solver_sha256": sha256(solver),
        "geometry_seed": GEOMETRY_SEED,
        "topology_seed": TOPOLOGY_SEED,
        "frames": FRAMES,
        "linear_subdivisions": SUBDIVISIONS,
        "cases": {},
    }
    summary = output / "RUN4_GEOMETRY.json"
    for scenario in CASES:
        root = output / scenario
        root.mkdir()
        mesh = root / "mesh"
        command = [str(solver), str(root / "native.csv"), str(FRAMES),
                   scenario, str(GEOMETRY_SEED), str(TOPOLOGY_SEED), "1", str(mesh)]
        case = {"command": command}
        receipt["cases"][scenario] = case
        try:
            with (root / "native.log").open("w", encoding="utf-8") as log:
                subprocess.run(command, stdout=log, stderr=subprocess.STDOUT,
                               check=True, timeout=1800)
            findings = audit(mesh, root / "independent_geometry.json", SUBDIVISIONS,
                             require_zero=False)
            case["geometry"] = {
                key: findings[key] for key in (
                    "original_initial_configuration_intersecting_pairs",
                    "source_endpoint_piercing_total",
                    "source_linear_subframe_piercing_total",
                )
            }
            with (root / "native.csv").open(newline="", encoding="utf-8") as stream:
                reference = [row for row in csv.DictReader(stream)
                             if row["policy"] == "sap_rebuild"]
            if [int(row["frame"]) for row in reference] != list(range(FRAMES)):
                raise ValueError("SAP contact counters are missing frames")
            case["same_sheet_corrections"] = sum(int(row["self_contacts"]) for row in reference)
            case["sphere_corrections"] = sum(int(row["sphere_contacts"]) for row in reference)
            make(mesh, root / "replay.html")
            render(source_data(mesh), root / "replay.gif", stride=4, fps=12)
        except (OSError, subprocess.SubprocessError, ValueError, RuntimeError) as exc:
            case["error"] = str(exc)
        finally:
            case["sha256"] = {str(path.relative_to(root)): sha256(path)
                              for path in sorted(root.rglob("*")) if path.is_file()}
            summary.write_text(json.dumps(receipt, indent=2) + "\n", encoding="utf-8")
        print(scenario, case.get("geometry", case.get("error")), flush=True)
    return not any("error" in case for case in receipt["cases"].values())


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solver", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    args = parser.parse_args()
    if not args.solver.is_file() or not os.access(args.solver, os.X_OK):
        parser.error("Build ccp_rbc_coupled_tournament before launching Run 4")
    if args.output.exists():
        parser.error("Run 4 requires a new evidence directory")
    missing = [name for name in ("numpy", "PIL") if importlib.util.find_spec(name) is None]
    if missing:
        parser.error("Missing render dependencies: " + ", ".join(missing))
    if not run(args.solver.resolve(), args.output.resolve()):
        raise SystemExit(1)


if __name__ == "__main__":
    main()
