#!/usr/bin/env python3
"""Preregister and run Run 3 paired coupled-solver evidence.

The fixed Run-3 seed pairs are crossed with free, pull, and fold. Each
scenario/seed cell receives a strict independent-oracle audit and a separate
untimed-oracle timing run. CSVs, native logs, executable/source hashes, and
parity checks are preserved in a new output directory. This is one native
experiment batch; do not rerun it to replace negative results.
"""
from __future__ import annotations

import argparse
import csv
import hashlib
import json
import json
import math
import platform
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path


SCHEMA = "kyoto-rbc-run03-paired-coupled-study-v1"
SCENARIOS = ("free", "pull", "fold")
SEED_PAIRS = ((20261123, 20261173), (20261129, 20261179),
              (20261201, 20261251))
POLICIES = ("sap_rebuild", "global_guard", "frozen_v4", "rbc_indexed",
            "rbc_flat")
INTEGER_PARITY_FIELDS = (
    "candidate_pairs", "precise_tests", "self_contacts", "sphere_contacts",
    "self_crossings", "velocity_clamps", "oracle_misses",
    "geometric_self_intersections",
)
FLOAT_PARITY_FIELDS = ("max_stretch", "max_position_diff_sap")


def sha256(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as stream:
        for block in iter(lambda: stream.read(1024 * 1024), b""):
            h.update(block)
    return h.hexdigest()


def git_info(root: Path) -> dict:
    def git(*args: str) -> str:
        result = subprocess.run(["git", "-C", str(root), *args],
                                capture_output=True, text=True, check=False)
        return result.stdout.strip() if result.returncode == 0 else "unavailable"
    return {"commit": git("rev-parse", "HEAD"),
            "branch": git("branch", "--show-current"),
            "working_tree_status": git("status", "--short")}


def make_plan(root: Path, solver: Path, output: Path, frames: int) -> dict:
    trials = []
    for geometry_seed, topology_seed in SEED_PAIRS:
        for scenario in SCENARIOS:
            key = f"{scenario}-g{geometry_seed}-t{topology_seed}"
            trials.append({"trial_id": key, "scenario": scenario,
                           "geometry_seed": geometry_seed,
                           "topology_seed": topology_seed})
    return {
        "schema": SCHEMA,
        "preregistered_at_utc": datetime.now(timezone.utc).isoformat(),
        "experiment_slot": "Run 3 of 5",
        "experiment_type": "paired whole-solver coupled cloth study",
        "solver_path": str(solver.resolve()),
        "solver_sha256": sha256(solver),
        "launcher_path": str(Path(__file__).resolve()),
        "launcher_sha256": sha256(Path(__file__).resolve()),
        "repository": git_info(root),
        "machine": platform.platform(),
        "python": sys.version,
        "frames": frames,
        "scenarios": list(SCENARIOS),
        "seed_pairs": [{"geometry_seed": g, "topology_seed": t}
                        for g, t in SEED_PAIRS],
        "policies": list(POLICIES),
        "strict_audit": {
            "strict_audit": 1,
            "purpose": "independent oracle gate on every RBC solver query",
            "timing_use": "correctness only; do not use for timing scores"},
        "timing": {
            "strict_audit": 0,
            "purpose": "whole-step and broad/narrow timings without strict oracle overhead"},
        "trial_order": ["all strict audits in listed order",
                        "all timing runs in listed order"],
        "output_directory": str(output.resolve()),
        "trials": trials,
        "claim_limits": [
            "One Mac and one timing session; no independent-session A/A control",
            "Repeated frames within a trajectory are not independent samples",
            "Equal candidates under the same integrator imply same physics; this tests solver cost, not superior physical fidelity",
            "Not calibrated FEM, true swept CCD, or external IPC solver evidence",
        ],
    }


def read_rows(path: Path, trial: dict, frames: int,
              strict_value: int) -> dict[tuple[int, str], dict[str, str]]:
    with path.open(newline="", encoding="utf-8") as stream:
        rows = list(csv.DictReader(stream))
    if len(rows) != frames * len(POLICIES):
        raise ValueError(f"{path}: expected {frames * len(POLICIES)} rows, got {len(rows)}")
    observed: dict[tuple[int, str], dict[str, str]] = {}
    for row in rows:
        key = (int(row["frame"]), row["policy"])
        if key in observed or row["policy"] not in POLICIES:
            raise ValueError(f"{path}: duplicate or unexpected policy/frame {key}")
        if (row["scenario"] != trial["scenario"] or
                int(row["geometry_seed"]) != trial["geometry_seed"] or
                int(row["topology_seed"]) != trial["topology_seed"]):
            raise ValueError(f"{path}: native source identity differs from preregistration")
        if int(row["strict_audit"]) != strict_value:
            raise ValueError(f"{path}: strict_audit flag mismatch")
        if int(row["oracle_misses"]) != 0:
            raise ValueError(f"{path}: native oracle miss in {key}")
        if float(row["max_position_diff_sap"]) > 1e-7:
            raise ValueError(f"{path}: physical state diverged from SAP in {key}")
        if not all(math.isfinite(float(row[field]))
                   for field in ("step_ms", "broad_ms", "narrow_ms", "max_stretch")):
            raise ValueError(f"{path}: nonfinite metric in {key}")
        if strict_value and row["policy"] in ("rbc_indexed", "rbc_flat"):
            if int(row["oracle_checked"]) != 1:
                raise ValueError(f"{path}: strict RBC query lacked oracle receipt in {key}")
        if not strict_value and int(row["oracle_checked"]) != 0:
            raise ValueError(f"{path}: timing run unexpectedly enabled strict oracle in {key}")
        observed[key] = row
    expected = {(frame, policy) for frame in range(frames) for policy in POLICIES}
    if set(observed) != expected:
        raise ValueError(f"{path}: missing frame or policy rows")
    return observed


def check_parity(audit: dict, timing: dict) -> dict:
    if set(audit) != set(timing):
        raise ValueError("Strict and timing runs have different frame/policy coverage")
    for key in audit:
        a, b = audit[key], timing[key]
        for field in INTEGER_PARITY_FIELDS:
            if int(a[field]) != int(b[field]):
                raise ValueError(f"strict/timing parity failure {key}: {field}")
        for field in FLOAT_PARITY_FIELDS:
            if not math.isclose(float(a[field]), float(b[field]),
                                rel_tol=1e-9, abs_tol=1e-9):
                raise ValueError(f"strict/timing parity failure {key}: {field}")
    return {"all_candidate_counts_and_contact_counters_match": True,
            "all_physical_state_and_stretch_diagnostics_match": True,
            "oracle_checked_is_run_specific": True,
            "rows_compared": len(audit)}


def percentile95(values: list[float]) -> float:
    ordered = sorted(values)
    return ordered[max(0, math.ceil(0.95 * len(ordered)) - 1)]


def summarize_timing(output: Path, plan: dict, warmup: int = 8) -> dict:
    per_trial = []
    v4_over_flat, guard_over_flat, contact_rich_trials = [], [], []
    for trial in plan["trials"]:
        path = output / "timing" / trial["trial_id"] / "NATIVE_COUPLED.csv"
        with path.open(newline="", encoding="utf-8") as stream:
            rows = list(csv.DictReader(stream))
        by_policy = {policy: [] for policy in POLICIES}
        for row in rows:
            if int(row["frame"]) >= warmup:
                by_policy[row["policy"]].append(row)
        if any(len(by_policy[name]) != plan["frames"] - warmup
               for name in POLICIES):
            raise ValueError(f"{path}: incomplete post-warmup timing observations")
        stats = {}
        for policy, observations in by_policy.items():
            stats[policy] = {}
            for metric in ("step_ms", "broad_ms", "narrow_ms"):
                values = [float(row[metric]) for row in observations]
                stats[policy][metric] = {
                    "mean": sum(values) / len(values), "p95": percentile95(values)}
        means = {policy: stats[policy]["step_ms"]["mean"] for policy in POLICIES}
        if min(means.values()) <= 0:
            raise ValueError(f"{path}: nonpositive mean whole-step time")
        v4_over_flat.append(means["frozen_v4"] / means["rbc_flat"])
        guard_over_flat.append(means["global_guard"] / means["rbc_flat"])
        sap = by_policy["sap_rebuild"]
        self_contacts = sum(int(row["self_contacts"]) for row in sap)
        sphere_contacts = sum(int(row["sphere_contacts"]) for row in sap)
        contact_rich = self_contacts + sphere_contacts > 0
        if contact_rich:
            contact_rich_trials.append(trial["trial_id"])
        per_trial.append({**trial, "post_warmup_frames": len(sap),
                          "policy_timing_ms": stats,
                          "paired_step_ratios_baseline_over_flat": {
                              "frozen_v4_over_rbc_flat": v4_over_flat[-1],
                              "global_guard_over_rbc_flat": guard_over_flat[-1]},
                          "SAP_reference_self_contact_corrections": self_contacts,
                          "SAP_reference_sphere_contact_corrections": sphere_contacts,
                          "contact_rich": contact_rich})

    def score(values: list[float]) -> dict:
        geometric_mean = math.exp(sum(math.log(v) for v in values) / len(values))
        return {"geometric_mean_baseline_over_flat": geometric_mean,
                "scene_wins_for_flat": sum(value > 1.0 for value in values),
                "scene_count": len(values), "per_trial_ratios": values}

    return {
        "warmup_frames_excluded": warmup,
        "timing_frames_per_trial": plan["frames"] - warmup,
        "scene_unit": "scenario x geometry/topology seed pair; frames are not independent scenes",
        "paired_whole_step_scores": {
            "frozen_v4_over_rbc_flat": score(v4_over_flat),
            "global_guard_over_rbc_flat": score(guard_over_flat)},
        "contact_rich_reporting": {
            "reference_policy": "sap_rebuild",
            "contact_rich_trial_count": len(contact_rich_trials),
            "trial_count": len(per_trial),
            "contact_rich_trial_ids": contact_rich_trials,
            "definition": "at least one native SAP self or sphere contact correction after warmup"},
        "per_trial": per_trial,
    }


def check_mesh_parity(audit_dir: Path, timing_dir: Path) -> dict:
    compared = 0
    stable_frame_metrics = ("self_contacts", "sphere_contacts", "self_crossings",
                            "geometric_self_intersections")
    for policy in POLICIES:
        audit_path = audit_dir / (policy + ".jsonl")
        timing_path = timing_dir / (policy + ".jsonl")
        a_lines = audit_path.read_text("utf-8").splitlines()
        b_lines = timing_path.read_text("utf-8").splitlines()
        if len(a_lines) != len(b_lines) or not a_lines:
            raise ValueError(f"strict/timing mesh coverage differs for {policy}")
        for index, (a_line, b_line) in enumerate(zip(a_lines, b_lines)):
            a, b = json.loads(a_line), json.loads(b_line)
            for field in ("type", "policy", "scenario", "geometry_seed",
                          "topology_seed", "triangles", "triangle_sheets",
                          "initial_positions", "frame", "positions", "spheres"):
                if a.get(field) != b.get(field):
                    raise ValueError(
                        f"strict/timing mesh state differs for {policy} line {index}: {field}")
            if "metrics" in a:
                for field in stable_frame_metrics:
                    if a["metrics"].get(field) != b["metrics"].get(field):
                        raise ValueError(
                            f"strict/timing mesh contact parity differs for {policy} line {index}: {field}")
            compared += 1
    return {"all_five_policy_mesh_positions_identical": True,
            "all_mesh_geometry_and_stable_contact_metrics_identical": True,
            "jsonl_records_compared": compared}


def execute(solver: Path, output: Path, frames: int, plan_only: bool) -> dict:
    if not solver.is_file():
        raise FileNotFoundError("Build the native executable first: " + str(solver))
    if not solver.stat().st_mode & 0o111:
        raise PermissionError("Native solver is not executable: " + str(solver))
    if not 16 <= frames <= 160:
        raise ValueError("Run 3 requires 16..160 native frames")
    if output.exists():
        raise FileExistsError("Refusing to overwrite preregistered evidence: " + str(output))
    root = Path(__file__).resolve().parents[1]
    plan = make_plan(root, solver, output, frames)
    output.mkdir(parents=True, exist_ok=False)
    plan_path = output / "PREREGISTRATION.json"
    plan_path.write_text(json.dumps(plan, indent=2) + "\n", encoding="utf-8")
    (output / "PREREGISTRATION.sha256").write_text(
        sha256(plan_path) + "  PREREGISTRATION.json\n", encoding="utf-8")
    if plan_only:
        print("Prepared Run 3 preregistration:", plan_path, flush=True)
        return plan

    receipts = []
    for phase, strict in (("strict-audit", 1), ("timing", 0)):
        for trial in plan["trials"]:
            trial_dir = output / phase / trial["trial_id"]
            trial_dir.mkdir(parents=True, exist_ok=False)
            mesh_dir = trial_dir / "mesh"
            csv_path = trial_dir / "NATIVE_COUPLED.csv"
            log_path = trial_dir / "native.log"
            argv = [str(solver.resolve()), str(csv_path.resolve()), str(frames),
                    trial["scenario"], str(trial["geometry_seed"]),
                    str(trial["topology_seed"]), str(strict), str(mesh_dir.resolve())]
            process = subprocess.run(argv, capture_output=True, text=True,
                                     timeout=1800, check=False)
            log_path.write_text("COMMAND " + json.dumps(argv) + "\n" +
                                process.stdout + process.stderr, encoding="utf-8")
            receipt = {"phase": phase, **trial, "argv": argv,
                       "return_code": process.returncode,
                       "native_csv": str(csv_path.relative_to(output)),
                       "native_log": str(log_path.relative_to(output)),
                       "native_log_sha256": sha256(log_path)}
            if process.returncode != 0:
                receipts.append(receipt)
                write_receipts(output, receipts)
                raise RuntimeError("Native run failed; evidence preserved in " + str(log_path))
            rows = read_rows(csv_path, trial, frames, strict)
            receipt["native_csv_sha256"] = sha256(csv_path)
            receipt["native_row_count"] = len(rows)
            receipt["mesh_jsonl_sha256"] = {
                path.name: sha256(path) for path in sorted(mesh_dir.glob("*.jsonl"))}
            if len(receipt["mesh_jsonl_sha256"]) != len(POLICIES):
                raise ValueError("Native run did not emit all five policy mesh receipts")
            receipts.append(receipt)
            write_receipts(output, receipts)
            print(f"PASS {phase} {trial['trial_id']} rows={len(rows)}", flush=True)

    parity = {}
    for trial in plan["trials"]:
        key = trial["trial_id"]
        audit_csv = output / "strict-audit" / key / "NATIVE_COUPLED.csv"
        timing_csv = output / "timing" / key / "NATIVE_COUPLED.csv"
        trial_parity = check_parity(read_rows(audit_csv, trial, frames, 1),
                                    read_rows(timing_csv, trial, frames, 0))
        trial_parity.update(check_mesh_parity(
            output / "strict-audit" / key / "mesh",
            output / "timing" / key / "mesh"))
        parity[key] = trial_parity
    result = {
        "schema": SCHEMA,
        "preregistration_sha256": sha256(plan_path),
        "solver_sha256": plan["solver_sha256"],
        "launcher_sha256": plan["launcher_sha256"],
        "strict_and_timing_trial_count": len(receipts),
        "strict_timing_parity": parity,
        "timing_summary": summarize_timing(output, plan),
        "native_receipts": receipts,
        "status": "all strict audits passed; all timing runs passed; paired parity passed",
        "limits": plan["claim_limits"],
    }
    (output / "RUN03_RESULTS.json").write_text(
        json.dumps(result, indent=2) + "\n", encoding="utf-8")
    summary = result["timing_summary"]
    lines = [
        "# Run 3 paired coupled-solver timing summary", "",
        f"Warmup frames excluded: {summary['warmup_frames_excluded']}; "
        f"post-warmup samples per trial: {summary['timing_frames_per_trial']}.",
        "Ratios above 1 favor RBC Flat. A scene is one scenario/seed pair; "
        "frames are not independent samples.", "",
        "| Paired comparison | Geometric mean baseline / Flat | Flat wins |",
        "|---|---:|---:|",
    ]
    for name, item in summary["paired_whole_step_scores"].items():
        lines.append(f"| {name.replace('_', ' ')} | "
                     f"{item['geometric_mean_baseline_over_flat']:.5f}x | "
                     f"{item['scene_wins_for_flat']}/{item['scene_count']} |")
    lines += ["", "## Contact coverage", "",
              f"SAP had post-warmup self or sphere corrections in "
              f"{summary['contact_rich_reporting']['contact_rich_trial_count']}/"
              f"{summary['contact_rich_reporting']['trial_count']} trials.",
              "", "## Per-trial policy means and p95 (milliseconds)", "",
              "| Trial | Policy | Step mean / p95 | Broad mean / p95 | Narrow mean / p95 | SAP self / sphere corrections |",
              "|---|---|---:|---:|---:|---:|"]
    for trial in summary["per_trial"]:
        for policy in POLICIES:
            timing = trial["policy_timing_ms"][policy]
            lines.append(
                f"| {trial['trial_id']} | {policy} | "
                f"{timing['step_ms']['mean']:.5f} / {timing['step_ms']['p95']:.5f} | "
                f"{timing['broad_ms']['mean']:.5f} / {timing['broad_ms']['p95']:.5f} | "
                f"{timing['narrow_ms']['mean']:.5f} / {timing['narrow_ms']['p95']:.5f} | "
                f"{trial['SAP_reference_self_contact_corrections']} / "
                f"{trial['SAP_reference_sphere_contact_corrections']} |")
    lines += ["", "## Limits", ""] + ["- " + text for text in plan["claim_limits"]]
    (output / "RUN03_RESULTS.md").write_text("\n".join(lines) + "\n",
                                                encoding="utf-8")
    write_receipts(output, receipts)
    print("PASS Run 3 coupled evidence and strict/timing parity:", output,
          flush=True)
    return result


def write_receipts(output: Path, receipts: list[dict]) -> None:
    (output / "NATIVE_RECEIPTS.json").write_text(
        json.dumps({"schema": SCHEMA, "receipts": receipts}, indent=2) + "\n",
        encoding="utf-8")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--solver", required=True, type=Path)
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--frames", type=int, default=48)
    parser.add_argument("--plan-only", action="store_true",
                        help="write and hash the preregistration without launching native runs")
    args = parser.parse_args()
    try:
        execute(args.solver, args.output, args.frames, args.plan_only)
    except Exception as exc:
        parser.exit(1, f"FAIL Run 3: {exc}\n")


if __name__ == "__main__":
    main()
