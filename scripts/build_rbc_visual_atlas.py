#!/usr/bin/env python3
"""Build the offline atlas from the archived Run 3 and Run 4 captures."""

import argparse
import json
from pathlib import Path

import numpy as np

from render_rbc_physics_studio import POLICIES, file_sha256, source_data


ROOT = Path(__file__).resolve().parents[1]
TRIAL = "fold-g20261123-t20261173"
CASES = ("rounded_fold_relax", "prefold_relax", "fold_over")


def load_case(path, expected_hashes):
    sources = source_data(path)
    hashes = {policy: file_sha256(sources[policy][2]) for policy in POLICIES}
    if hashes != expected_hashes:
        raise ValueError(f"Source hashes disagree with native receipts: {path}")
    header, frames, _ = sources["sap_rebuild"]
    initial = np.asarray(header["initial_positions"], dtype=float)
    points = np.asarray([frame["positions"] for frame in frames], dtype=float)
    triangles = np.asarray(header["triangles"], dtype=int)
    edges = np.unique(np.sort(np.concatenate((triangles[:, [0, 1]],
                                             triangles[:, [1, 2]],
                                             triangles[:, [0, 2]])), axis=1), axis=0)
    a, b = edges.T
    rest = np.linalg.norm(initial[a] - initial[b], axis=1)
    valid = rest > 1e-12
    a, b, rest = a[valid], b[valid], rest[valid]
    relative_change = 100 * np.abs(np.linalg.norm(points[:, a] - points[:, b], axis=2) / rest - 1)
    edge_change = np.zeros(points.shape[:2])
    for index, changes in enumerate(relative_change):
        np.maximum.at(edge_change[index], a, changes)
        np.maximum.at(edge_change[index], b, changes)
    motion = np.linalg.norm(np.diff(points, axis=0, prepend=initial[None]), axis=2)
    metrics = {policy: [[f["metrics"][key] for key in ("step_ms", "broad_ms")]
                        for f in sources[policy][1]] for policy in ("frozen_v4", "rbc_flat")}
    return {
        "triangles": triangles.ravel().tolist(),
        "points": points.reshape(len(points), -1).tolist(),
        "strain": edge_change.round(5).tolist(), "motion": motion.round(7).tolist(),
        "spheres": [f["spheres"] for f in frames],
        "piercings": [f["metrics"]["geometric_self_intersections"] for f in frames],
        "corrections": [f["metrics"]["self_contacts"] for f in frames],
        "metrics": metrics, "sources": hashes,
    }


def build(run2, run3, run4, three, output):
    if output.exists():
        raise FileExistsError(output)
    geometry = json.loads((run4 / "RUN4_GEOMETRY.json").read_text())["cases"]
    native = json.loads((run3 / "RUN03_RESULTS.json").read_text())
    timing = next(row for row in native["native_receipts"]
                  if row["trial_id"] == TRIAL and row["phase"] == "timing")
    timing_dir = run3 / "timing" / TRIAL / "mesh"
    payload = {case: load_case(run4 / case / "mesh", {
        policy: geometry[case]["sha256"][f"mesh/{policy}.jsonl"] for policy in POLICIES
    }) for case in CASES}
    timing_hashes = {policy: timing["mesh_jsonl_sha256"][f"{policy}.jsonl"] for policy in POLICIES}
    payload["timing"] = load_case(timing_dir, timing_hashes)
    payload["audit"] = {case: geometry[case]["geometry"] for case in CASES}
    payload["summary"] = native["timing_summary"]["paired_whole_step_scores"]
    heldout = json.loads(run2.read_text())
    if not heldout["all_methods_exact_against_fresh_sap"]:
        raise ValueError("The held-out query cohort failed its pair oracle")
    payload["terrain"] = {key: cell["v4_over_flat_query_geomean"]
                          for key, cell in heldout["strata"].items()}
    template = (ROOT / "web" / "rbc_visual_atlas.html").read_text()
    runtime = three.read_text().replace("</script", r"<\/script")
    data = json.dumps(payload, separators=(",", ":"), allow_nan=False).replace("<", "\\u003c")
    output.parent.mkdir(parents=True, exist_ok=True)
    html = template.replace("__THREE_RUNTIME__", runtime).replace("__ATLAS_DATA__", data)
    with output.open("x", encoding="utf-8") as file:
        file.write(html)
    print(output)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--run2", required=True, type=Path, help="Run 2 JSON results")
    parser.add_argument("--run3", required=True, type=Path)
    parser.add_argument("--run4", required=True, type=Path)
    parser.add_argument("--three", required=True, type=Path,
                        help="Three.js r160.1 standalone distribution")
    parser.add_argument("--output", required=True, type=Path)
    args = parser.parse_args()
    build(args.run2, args.run3, args.run4, args.three, args.output)
