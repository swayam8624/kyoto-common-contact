#!/usr/bin/env python3
"""Run the preregistered Run-2 held-out RBC full-pair study.

This launcher creates untouched material AABB streams using fixed seeds, then
hands their SHA-256 manifest to the existing 11-policy repeated native runner.
It does not launch the separate coupled cloth solver or claim full-step speed.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import platform
import statistics
import subprocess
import sys
import time
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_kyoto_decision_coverage import snapshot_metadata, sha256
from run_rbc_final_repeated import run as run_repeated

# Fixed before the Run-2 measurements. These differ from the original Run-1
# pilot's 36 inspected sources and the older HELDOUT tuple in the legacy
# Kyoto geometry study. Do not change after any Run-2 result is inspected.
SEEDS = (
    {"motion": 94001, "geometry": 84011, "topology": 84017},
    {"motion": 94009, "geometry": 84029, "topology": 84031},
    {"motion": 94033, "geometry": 84053, "topology": 84059},
    {"motion": 94079, "geometry": 84073, "topology": 84083},
)
MATERIALS = ("cloth", "sponge", "cushion", "soft_ball", "spring", "mixed")
REGIMES = ("rapid", "shear", "impact")
BUDGETS = (128, 512, 1024)


def gm(values: list[float]) -> float:
    if not values or any(not math.isfinite(x) or x <= 0 for x in values):
        raise ValueError("Geometric mean requires positive finite ratios")
    return math.exp(statistics.mean(math.log(x) for x in values))


def bootstrap_cluster_gm(records: list[dict], field: str,
                         draws: int = 10000) -> list[float]:
    """Percentile interval by resampling independent seed bundles, not frames."""
    import random
    by_seed: dict[int, list[float]] = {}
    for record in records:
        by_seed.setdefault(int(record["seed_index"]), []).append(
            float(record[field]))
    keys = sorted(by_seed)
    if len(keys) < 2:
        return [gm([float(r[field]) for r in records])] * 2
    rng = random.Random(902102)
    samples = []
    for _ in range(draws):
        chosen = [rng.choice(keys) for _ in keys]
        samples.append(gm([value for key in chosen for value in by_seed[key]]))
    samples.sort()
    return [samples[int(.025 * (draws - 1))],
            samples[int(.975 * (draws - 1))]]


def stratified_report(repeated: dict, seed_lookup: dict[str, int]) -> dict:
    records = []
    source_by_path = {str(Path(s["source"])): s
                      for s in repeated.get("_registered_sources", [])}
    for scene in repeated["scenes"]:
        source = Path(scene["source"])
        meta = source_by_path[str(source)]
        material, regime, budget = meta["material"], meta["regime"], meta["budget"]
        label = source.stem
        seed_index = seed_lookup[label]
        means = scene["result"]["per_method_mean_ms"]
        v4_flat = means["guard_sap_bounded_trial_frozen"] / means["rbc_flat_045"]
        guard_flat = means["guard_045_A"] / means["rbc_flat_045"]
        records.append({
            "material": material, "regime": regime, "budget": budget,
            "seed_index": seed_index, "source_sha256": scene["source_sha256"],
            "v4_over_flat": v4_flat, "guard_over_flat": guard_flat,
            "flat_wins_v4": v4_flat > 1.0,
            "guard_aa_ratio": scene["result"]["guardA_over_guardB"],
        })
    groups = {}
    for material in MATERIALS:
        for regime in REGIMES:
            for budget in BUDGETS:
                group = [r for r in records if (r["material"], r["regime"], r["budget"]) ==
                         (material, regime, budget)]
                if not group:
                    continue
                ratios = [r["v4_over_flat"] for r in group]
                groups[f"{material}/{regime}/{budget}"] = {
                    "independent_seed_bundles": len(group),
                    "v4_over_flat_query_geomean": gm(ratios),
                    "flat_wins": sum(r > 1 for r in ratios),
                    "per_seed_ratios": ratios,
                }
    return {"scenes": records, "strata": groups}


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--exporter", type=Path, required=True)
    parser.add_argument("--replayer", type=Path, required=True)
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--repeats", type=int, default=4)
    parser.add_argument("--warmup", type=int, default=8)
    parser.add_argument("--frames", type=int, default=60)
    parser.add_argument("--timeout", type=int, default=600)
    args = parser.parse_args()
    if args.output.exists():
        parser.error("Refusing to overwrite an evidence directory")
    if (not args.exporter.is_file() or not args.replayer.is_file() or
            not os.access(args.exporter, os.X_OK) or
            not os.access(args.replayer, os.X_OK)):
        parser.error("Build the native exporter and repeated runner first")
    if not 2 <= args.repeats <= 32 or not 48 <= args.frames <= 300:
        parser.error("Run 2 requires 2..32 repeats and 48..300 frames")
    if not 0 <= args.warmup < args.frames or args.timeout < 1:
        parser.error("Invalid warmup or subprocess timeout")

    output = args.output.resolve()
    output.mkdir(parents=True, exist_ok=False)
    commit = subprocess.run(["git", "rev-parse", "HEAD"], capture_output=True,
                            text=True, check=True).stdout.strip()
    branch = subprocess.run(["git", "branch", "--show-current"], capture_output=True,
                            text=True, check=True).stdout.strip()
    dirty = subprocess.run(["git", "status", "--short"], capture_output=True,
                           text=True, check=True).stdout.splitlines()
    input_code = [Path(__file__).resolve(),
                  Path(__file__).with_name("run_rbc_final_repeated.py"),
                  Path(__file__).with_name("run_kyoto_decision_coverage.py"),
                  Path(__file__).resolve().parents[1] / "apps" / "rbc_final_repeated.cpp",
                  Path(__file__).resolve().parents[1] / "apps" / "material_snapshot_export.cpp"]
    preregistration = {
        "schema": "rbc-run2-preregistration-v1", "frozen_before_source_generation": True,
        "git_commit": commit, "git_branch": branch, "git_status_short": dirty,
        "exporter_sha256": sha256(args.exporter.resolve()),
        "replayer_sha256": sha256(args.replayer.resolve()),
        "input_code_sha256": {str(p): sha256(p) for p in input_code if p.is_file()},
        "fixed_seed_bundles": list(SEEDS), "materials": list(MATERIALS),
        "regimes": list(REGIMES), "budgets": list(BUDGETS),
        "frames": args.frames, "repeats": args.repeats,
        "warmup_frames": args.warmup,
        "native_command_template": [str(args.replayer.resolve()), "<source>",
                                     "<csv>", str(args.repeats), str(args.warmup)],
        "untouched_output_directory": str(output),
    }
    preregistration_path = output / "RUN02_PREREGISTRATION.json"
    preregistration_path.write_text(json.dumps(preregistration, indent=2) + "\n",
                                    encoding="utf-8")
    snapshots = output / "snapshots"
    logs = output / "generator_logs"
    snapshots.mkdir()
    logs.mkdir()
    started = time.time()
    sources = []
    seed_lookup = {}
    for material in MATERIALS:
        for regime in REGIMES:
            for budget in BUDGETS:
                for seed_index, seed in enumerate(SEEDS):
                    label = (f"{material}-{regime}-budget-{budget}-"
                             f"seed-{seed_index}-m{seed['motion']}-"
                             f"g{seed['geometry']}-t{seed['topology']}")
                    snapshot = snapshots / (label + ".kmcb")
                    command = [str(args.exporter.resolve()), str(snapshot), material,
                               str(budget), str(args.frames), str(seed["motion"]),
                               regime, str(seed["geometry"]), str(seed["topology"])]
                    log = logs / (label + ".log")
                    with log.open("x", encoding="utf-8") as fd:
                        fd.write("COMMAND: " + " ".join(command) + "\n")
                        fd.flush()
                        result = subprocess.run(command, stdout=fd,
                                                stderr=subprocess.STDOUT,
                                                timeout=args.timeout, check=False)
                    if result.returncode:
                        raise RuntimeError("Native source generation failed: " + str(log))
                    metadata = snapshot_metadata(snapshot)
                    if metadata["frames"] != args.frames or metadata["seed"] != seed["motion"]:
                        raise ValueError("Generated KYOTOM01 header disagrees with preregistration")
                    source_hash = sha256(snapshot)
                    sources.append({"material": material, "source": str(snapshot),
                                    "sha256": source_hash, "budget": budget,
                                    "regime": regime, **seed,
                                    "seed_index": seed_index,
                                    "actual_n": metadata["n"]})
                    seed_lookup[snapshot.stem] = seed_index
    manifest = output / "HELDOUT_SOURCE_MANIFEST.json"
    manifest.write_text(json.dumps({
        "schema": "rbc-run2-locked-heldout-sources-v1",
        "preregistered": True, "sources": sources,
        "material_replays": [{"material": s["material"], "snapshot": s["source"],
                               "snapshot_sha256": s["sha256"]} for s in sources],
    }, indent=2) + "\n", encoding="utf-8")
    repeated_dir = output / "repeated_native"
    repeated = run_repeated(args.replayer.resolve(), manifest, repeated_dir,
                            args.repeats, args.warmup, 0)
    repeated["_registered_sources"] = sources
    # Correct the generic runner's historical-cohort label for this new source set.
    repeated["experiment_type"] = "PREREGISTERED UNTOUCHED RUN-2 HELD-OUT COHORT"
    repeated["cautions"] = [x for x in repeated["cautions"]
                            if "REUSED inspected" not in x]
    repeated["cautions"].insert(0,
        "Four fixed seed bundles were registered before measurement; no threshold tuning or seed replacement is allowed")
    repeated["flat_vs_v4_paired"]["status"] = (
        "HELD-OUT: preregistered independent Run-2 source cohort; descriptive repeated query times")
    result_path = repeated_dir / "RBC_FINAL_REPEATED_RESULTS.json"
    result_path.write_text(json.dumps(repeated, indent=2) + "\n", encoding="utf-8")
    receipt_lines = [
        "# Run 2 repeated full-pair native receipt", "",
        "This is the per-scene output from the existing repeated runner. The",
        "authoritative held-out cohort summary and stratified scores are in",
        "the parent `RUN02_HELDOUT_RESULTS.md` and JSON files.", "",
        f"Scenes: {repeated['source_scene_count']}; repetitions: {args.repeats}; warmup: {args.warmup}.",
        f"Guard A/B geometric mean: {repeated['flat_vs_v4_paired']['aa_geomean']:.5f}x.",
        f"V4/Flat query geometric mean: {repeated['flat_vs_v4_paired']['v4_over_flat_query_speedup_geomean']:.5f}x;",
        f"Flat wins {repeated['flat_vs_v4_paired']['flat_scene_wins']}/{repeated['flat_vs_v4_paired']['scenes']} scenes.",
        "", "## Receipt limits", "",
        "- Times are full-pair query timings, not coupled solver step timings.",
        "- SAP parity was checked per frame, policy and repetition.",
        "- A/A ratios are timing diagnostics, not population confidence intervals.",
        "- The parent Run-2 report is authoritative for held-out provenance and cohort scoring.",
    ]
    (repeated_dir / "RBC_FINAL_REPEATED_RESULTS.md").write_text(
        "\n".join(receipt_lines) + "\n", encoding="utf-8")
    scored = stratified_report(repeated, seed_lookup)
    ratios = [r["v4_over_flat"] for r in scored["scenes"]]
    interval = bootstrap_cluster_gm(scored["scenes"], "v4_over_flat")
    aa = [r["guard_aa_ratio"] for r in scored["scenes"]]
    cache = args.replayer.resolve().parent / "CMakeCache.txt"
    compiler_info = {"cache_found": False}
    if cache.is_file():
        cache_values = {}
        for line in cache.read_text(encoding="utf-8", errors="replace").splitlines():
            if line.startswith(("CMAKE_CXX_COMPILER:FILEPATH=", "CMAKE_BUILD_TYPE:STRING=")):
                key, value = line.split("=", 1)
                cache_values[key.split(":", 1)[0]] = value
        compiler = cache_values.get("CMAKE_CXX_COMPILER")
        compiler_info = {"cache_found": True, "cmake_cache_values": cache_values}
        if compiler and Path(compiler).is_file():
            probe = subprocess.run([compiler, "--version"], capture_output=True,
                                   text=True, check=False, timeout=10)
            compiler_info["version_output"] = (probe.stdout or probe.stderr).splitlines()[:2]
    report = {
        "schema": "rbc-run2-final-heldout-v1", "status": "complete",
        "started_unix": started, "finished_unix": time.time(),
        "host": platform.platform(), "python": sys.version,
        "machine": platform.machine(), "compiler": compiler_info,
        "git_commit": commit, "git_branch": branch, "git_status_short": dirty,
        "exporter_sha256": sha256(args.exporter.resolve()),
        "replayer_sha256": sha256(args.replayer.resolve()),
        "manifest_sha256": sha256(manifest), "repeats": args.repeats,
        "preregistration_sha256": sha256(preregistration_path),
        "warmup_frames": args.warmup, "frames": args.frames,
        "fixed_seed_bundles": list(SEEDS), "materials": list(MATERIALS),
        "regimes": list(REGIMES), "budgets": list(BUDGETS),
        "source_scene_count": len(sources), "sources": sources,
        "native_command": [str(args.replayer.resolve()), "<source>", "<csv>",
                           str(args.repeats), str(args.warmup)],
        "all_methods_exact_against_fresh_sap": repeated["all_natively_emitted_pair_sets_exact"],
        "flat_vs_v4": {
            "v4_over_flat_query_geomean": gm(ratios),
            "flat_wins": sum(x > 1 for x in ratios), "scenes": len(ratios),
            "seed_cluster_bootstrap_95_percentile_interval": interval,
            "unit_of_resampling": "four independent preregistered seed bundles; never frames/repetitions",
        },
        "guard_aa": {"geomean": gm(aa), "per_scene_ratios": aa,
                     "max_abs_deviation_from_one": max(abs(x - 1) for x in aa)},
        **scored,
        "limitations": [
            "Measures native full-pair query time only; not coupled solver step time",
            "Bootstrap samples only four seed bundles and is exploratory",
            "Material exporters are synthetic mass-spring AABB workloads, not calibrated real material data",
            "Fresh SAP pair hashes prove discrete current-frame candidate parity, not CCD or physical fidelity",
            "A/A measures same-program timing variability and is not a confidence interval",
        ],
    }
    (output / "RUN02_HELDOUT_RESULTS.json").write_text(
        json.dumps(report, indent=2) + "\n", encoding="utf-8")
    lines = ["# RBC Run 2 held-out full-pair study", "",
             f"Scenes: **{len(sources)}**; methods: 11; repetitions: {args.repeats}; warmup: {args.warmup} frames.",
             f"V4/Flat query geometric mean: **{gm(ratios):.5f}x**; Flat wins {sum(x > 1 for x in ratios)}/{len(ratios)} scenes.",
             f"Seed-cluster bootstrap 95% percentile interval: [{interval[0]:.5f}, {interval[1]:.5f}]x.",
             f"Guard A/A geometric mean: {gm(aa):.5f}x; maximum per-scene absolute deviation: {max(abs(x-1) for x in aa):.4f}.",
             "", "| Material | Regime | Budget | Seed bundles | V4/Flat GM | Flat wins |",
             "|---|---|---:|---:|---:|---:|"]
    for key, value in scored["strata"].items():
        material, regime, budget = key.split("/")
        lines.append(f"| {material} | {regime} | {budget} | {value['independent_seed_bundles']} | {value['v4_over_flat_query_geomean']:.5f}x | {value['flat_wins']}/4 |")
    lines += ["", "## Evidence limits", ""] + ["- " + x for x in report["limitations"]]
    (output / "RUN02_HELDOUT_RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print(output / "RUN02_HELDOUT_RESULTS.md")


if __name__ == "__main__":
    main()
