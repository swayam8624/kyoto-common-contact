#!/usr/bin/env python3
"""Prepare or replay the pinned ClothTransformer Run-5 cloth-only challenge.

Prepare with --prepare-only. A separate explicit --replay invocation consumes
the prepared SHA-locked manifest and launches the existing repeated exact-pair
runner. Only cloth vertices/triangles are converted; collider data is excluded.
"""
from __future__ import annotations

import argparse
import hashlib
import json
import math
import os
import struct
import subprocess
import sys
import urllib.request
from pathlib import Path

import numpy as np

sys.path.insert(0, str(Path(__file__).resolve().parent))
from run_rbc_final_repeated import run as run_repeated

DATASET = "YuCrazing/ClothTransformer-dataset"
REVISION = "46fed64ce734db67c004c46ed38703e5f6419f24"
BASE = f"https://huggingface.co/datasets/{DATASET}/resolve/{REVISION}"
HEADER = struct.Struct("<8sIIII")
BOX = struct.Struct("<6f")
FRAME_COUNT = 60
SAMPLES = (
    {"scenario": "static_object_collision", "path": "sims_collision_all_static_1k/sim_00708.npz",
     "bytes": 2198010, "sha256": "05d3a69e047a5a66c9e05c2940fca1c0d8726fbd930fbcc561290e7f81a471db"},
    {"scenario": "static_object_collision", "path": "sims_collision_all_static_1k/sim_00878.npz",
     "bytes": 2221700, "sha256": "8574be687708c0fdbebd8afaa039c45034431242f1f0668f1ed28498529e186d"},
    {"scenario": "animated_human_garment", "path": "sims_garment_anim_all/sim_00051.npz",
     "bytes": 9193012, "sha256": "d8bbdd373e1f9aa05b6d254e97d36ddd8e2f489511cb4d9eaaf363950f5eadbf"},
    {"scenario": "animated_human_garment", "path": "sims_garment_anim_all/sim_00000.npz",
     "bytes": 9811917, "sha256": "bca2f22722968bd2f915395f0fa7bdb262361cb36839431ede56efb594071234"},
    {"scenario": "robotic_manipulation", "path": "sims_grasp_all_case1/sim_00080.npz",
     "bytes": 2049143, "sha256": "754783c82bfc772c6b27afb823fa2477a6a72457ad6a5441f773c5cdf23210ae"},
    {"scenario": "robotic_manipulation", "path": "sims_grasp_all_case1/sim_00252.npz",
     "bytes": 4908320, "sha256": "b2c525a67b46bf9a1cab5c5f994b36e49181491ceaca108921f979d551427182"},
)


def digest(path: Path) -> str:
    h = hashlib.sha256()
    with path.open("rb") as source:
        for block in iter(lambda: source.read(1 << 20), b""):
            h.update(block)
    return h.hexdigest()


def selected_frames(total: int, count: int = FRAME_COUNT) -> list[int]:
    if total < count:
        raise ValueError(f"Need at least {count} source frames, got {total}")
    # Uniformly span the complete 240-frame trajectory. This fixed selection
    # is independent of outcomes; store indices in the source receipt.
    values = np.linspace(0, total - 1, count, dtype=np.float64)
    result = np.rint(values).astype(np.int64).tolist()
    if len(set(result)) != count:
        raise ValueError("Frame selection produced duplicate source frames")
    return result


def convert_npz(npz_path: Path, output: Path, sample: dict,
                expected_sha256: str | None = None) -> dict:
    """Write cloth triangle AABBs for the fixed 60-frame uniform sample."""
    actual_sha = digest(npz_path)
    if expected_sha256 is not None and actual_sha != expected_sha256:
        raise ValueError(f"Dataset NPZ SHA-256 mismatch: {npz_path}")
    if output.exists():
        raise FileExistsError(f"Refusing to overwrite source stream: {output}")
    with np.load(npz_path, allow_pickle=False) as data:
        if not {"traj", "triangles"}.issubset(data.files):
            raise ValueError("NPZ lacks cloth traj/triangles fields")
        traj = data["traj"]
        triangles = data["triangles"]
    if traj.ndim != 3 or traj.shape[2] != 3 or traj.dtype != np.float32:
        raise ValueError(f"Unexpected traj schema {traj.shape} {traj.dtype}")
    if triangles.ndim != 2 or triangles.shape[1] != 3 or triangles.dtype != np.int32:
        raise ValueError(f"Unexpected triangles schema {triangles.shape} {triangles.dtype}")
    frames, vertices, _ = traj.shape
    if triangles.shape[0] < 1 or triangles.shape[0] > 50000:
        raise ValueError("Triangle count outside KYOTOM01 capacity")
    if triangles.min() < 0 or triangles.max() >= vertices:
        raise ValueError("Triangle topology references a missing cloth vertex")
    if np.any(triangles[:, 0] == triangles[:, 1]) or \
       np.any(triangles[:, 1] == triangles[:, 2]) or \
       np.any(triangles[:, 0] == triangles[:, 2]):
        raise ValueError("Degenerate cloth triangle indices")
    if not np.isfinite(traj).all():
        raise ValueError("Non-finite cloth trajectory coordinate")
    indices = selected_frames(frames)
    output.parent.mkdir(parents=True, exist_ok=True)
    with output.open("xb") as stream:
        # KYOTOM01 carries one 24-byte AABB per stable primitive ID. Material
        # label 0 is cloth; seed field is a stable per-file identity tag.
        seed = int(hashlib.sha256(sample["path"].encode()).hexdigest()[:8], 16)
        stream.write(HEADER.pack(b"KYOTOM01", len(triangles), FRAME_COUNT,
                                 seed, 0))
        for frame in indices:
            corners = traj[frame, triangles, :].astype(np.float32, copy=False)
            lo = np.min(corners, axis=1)
            hi = np.max(corners, axis=1)
            bounds = np.concatenate((lo, hi), axis=1).astype("<f4", copy=False)
            if not np.isfinite(bounds).all():
                raise ValueError("Non-finite triangle AABB")
            stream.write(bounds.tobytes(order="C"))
    receipt = {
        "dataset": DATASET, "revision": REVISION, "source_path": sample["path"],
        "source_scenario": sample["scenario"], "source_npz_sha256": actual_sha,
        "source_npz_bytes": npz_path.stat().st_size,
        "expected_lfs_sha256": expected_sha256,
        "vertex_count": int(vertices), "triangle_count": int(len(triangles)),
        "source_frame_count": int(frames), "selected_frame_indices": indices,
        "selected_frame_count": FRAME_COUNT,
        "fps": 60, "dt_seconds": 1.0 / 60.0, "units": "dataset world units, Y-up",
        "conversion": "cloth-only triangle current-frame AABBs, zero padding",
        "included_fields": ["traj", "triangles"],
        "excluded_fields": ["collision_vertices", "collision_triangles", "collision_edges", "collision_vel"],
        "kmcb_path": str(output.resolve()), "kmcb_sha256": digest(output),
        "kmcb_bytes": output.stat().st_size,
        "interpretation_limits": [
            "External cloth-only AABB replay, not an official ClothTransformer score",
            "No collider primitives or cloth-collider interaction candidates are represented",
            "Triangle AABBs and current-frame SAP parity do not establish contact physics or CCD",
            "Uniform 60-frame subsampling retains source samples but may miss between-sample events",
        ],
    }
    return receipt


def download_sample(root: Path, sample: dict) -> Path:
    target = root / sample["path"]
    target.parent.mkdir(parents=True, exist_ok=True)
    if target.exists():
        if target.stat().st_size != sample["bytes"] or digest(target) != sample["sha256"]:
            raise ValueError(f"Existing sample is not the pinned file: {target}")
        return target
    if sample["bytes"] >= 30_000_000:
        raise ValueError("Refusing source file at or above 30 MB")
    url = f"{BASE}/{sample['path']}"
    request = urllib.request.Request(url, headers={"User-Agent": "Kyoto-Run5-Research/1.0"})
    with urllib.request.urlopen(request, timeout=60) as response, target.open("xb") as out:
        total = 0
        while True:
            block = response.read(1 << 20)
            if not block:
                break
            total += len(block)
            if total > 30_000_000 or total > sample["bytes"]:
                raise ValueError("Download exceeds preregistered per-file size limit")
            out.write(block)
    if target.stat().st_size != sample["bytes"] or digest(target) != sample["sha256"]:
        target.unlink(missing_ok=True)
        raise ValueError(f"Downloaded pinned sample failed byte/SHA receipt: {sample['path']}")
    return target


def prepare(output: Path, cache: Path) -> Path:
    if output.exists():
        raise FileExistsError("Refusing to overwrite Run-5 output directory")
    output.mkdir(parents=True, exist_ok=False)
    sources_dir = output / "cloth_only_sources"
    sources_dir.mkdir()
    receipts = []
    for sample in SAMPLES:
        npz = download_sample(cache, sample)
        stem = Path(sample["path"]).stem
        kmcb = sources_dir / (sample["scenario"] + "-" + stem + ".kmcb")
        receipt = convert_npz(npz, kmcb, sample, sample["sha256"])
        receipt["material"] = "cloth"
        receipt["snapshot_sha256"] = receipt["kmcb_sha256"]
        receipt["snapshot"] = str(kmcb.resolve())
        receipts.append(receipt)
        print("PREPARED", sample["path"], "->", kmcb, flush=True)
    # The existing repeated runner consumes this minimal schema. Extra
    # source/attribution metadata remains beside it in every receipt.
    manifest = {
        "schema": "rbc-run5-clothtransformer-pinned-challenge-v1",
        "dataset": DATASET, "revision": REVISION,
        "dataset_card_url": f"https://huggingface.co/datasets/{DATASET}",
        "license": "CC-BY-4.0",
        "attribution": (
            "Yu Zhang et al., ClothTransformer: Unified Latent-Space Transformers for Scalable Cloth Simulation, NeurIPS 2026, arXiv:2605.27852. "
            "The dataset card lists third-party asset terms; this replay excludes all collider arrays and uses only cloth trajectories/topology."),
        "sample_selection": "two smallest NPZ files by byte size in each of the three documented scenario folders, fixed before outcomes",
        "source_material": receipts,
        "material_replays": [{"material": r["material"], "snapshot": r["snapshot"],
                              "snapshot_sha256": r["snapshot_sha256"]} for r in receipts],
    }
    path = output / "RUN05_SOURCE_MANIFEST.json"
    path.write_text(json.dumps(manifest, indent=2) + "\n", encoding="utf-8")
    print("PREPARATION_COMPLETE", path)
    return path


def replay(output: Path, replayer: Path, repeats: int, warmup: int) -> None:
    if not output.is_dir():
        raise FileNotFoundError("Run --prepare-only first with the same --output")
    manifest = output / "RUN05_SOURCE_MANIFEST.json"
    if not manifest.is_file() or not replayer.is_file() or not os.access(replayer, os.X_OK):
        raise ValueError("Prepared manifest and executable repeated runner are required")
    document = json.loads(manifest.read_text(encoding="utf-8"))
    if document.get("revision") != REVISION or len(document.get("source_material", [])) != len(SAMPLES):
        raise ValueError("Prepared challenge manifest does not match locked revision/sample count")
    for receipt in document["source_material"]:
        source = Path(receipt["snapshot"])
        if not source.is_file() or digest(source) != receipt["snapshot_sha256"]:
            raise ValueError(f"Prepared source receipt failed: {source}")
    result = run_repeated(replayer.resolve(), manifest, output / "repeated_native",
                          repeats, warmup, 0)
    # The repeated-runner creates its per-source traces/logs and detailed JSON.
    report = {
        "schema": "rbc-run5-clothtransformer-challenge-result-v1",
        "experiment_type": "pinned external ClothTransformer cloth-only challenge",
        "manifest_sha256": digest(manifest), "replayer_sha256": digest(replayer),
        "repeats": repeats, "warmup": warmup,
        "all_methods_exact_against_fresh_sap": result["all_natively_emitted_pair_sets_exact"],
        "flat_vs_v4_paired": result["flat_vs_v4_paired"],
        "guard_aa_by_scene": [s["result"]["guardA_over_guardB"] for s in result["scenes"]],
        "scene_results": [
            {"source_material": source, "native_replay": scene}
            for source, scene in zip(document["source_material"], result["scenes"])
        ],
        "limitations": [
            "Only cloth-side triangle AABBs are tested; no collision geometry is represented",
            "This is not an official dataset score, a physical solver comparison or CCD validation",
            "Six selected trajectories are size-screened samples, not a statistically representative dataset sample",
            "Run-2 internal synthetic scenes and this external challenge must be reported separately",
        ],
    }
    (output / "RUN05_RESULTS.json").write_text(json.dumps(report, indent=2) + "\n",
                                                 encoding="utf-8")
    lines = ["# Run 5 ClothTransformer challenge", "",
             "Pinned external cloth-only triangle-AABB replay. The native repeated runner verified every emitted pair set against fresh SAP.", "",
             f"Samples: {len(result['scenes'])}; repeats: {repeats}; warmup frames: {warmup}.",
             f"V4/Flat paired query geometric mean: {result['flat_vs_v4_paired']['v4_over_flat_query_speedup_geomean']:.5f}x;",
             f"Flat wins {result['flat_vs_v4_paired']['flat_scene_wins']}/{result['flat_vs_v4_paired']['scenes']} scenes.",
             "", "| Scenario | NPZ source | Source SHA-256 | Triangle count | Native CSV SHA-256 |", "|---|---|---|---:|---|"]
    for source, scene in zip(document["source_material"], result["scenes"]):
        lines.append(f"| {source['source_scenario']} | `{source['source_path']}` | `{source['source_npz_sha256']}` | {source['triangle_count']} | `{scene['native_csv_sha256']}` |")
    lines += ["", "## Limits", ""] + ["- " + item for item in report["limitations"]]
    (output / "RUN05_RESULTS.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    print("RUN05_COMPLETE", output / "RUN05_RESULTS.md")


def main() -> None:
    parser = argparse.ArgumentParser(description=__doc__)
    modes = parser.add_mutually_exclusive_group(required=True)
    modes.add_argument("--prepare-only", action="store_true")
    modes.add_argument("--replay", action="store_true")
    parser.add_argument("--output", type=Path, required=True)
    parser.add_argument("--cache", type=Path, default=Path("output/cache/clothtransformer"))
    parser.add_argument("--replayer", type=Path, default=Path("build/kyoto-final-cpu/ccp_rbc_final_repeated"))
    parser.add_argument("--repeats", type=int, default=4)
    parser.add_argument("--warmup", type=int, default=8)
    args = parser.parse_args()
    if not 2 <= args.repeats <= 32 or not 0 <= args.warmup < FRAME_COUNT:
        parser.error("repeats must be 2..32 and warmup must precede frame 60")
    if args.prepare_only:
        prepare(args.output.resolve(), args.cache.resolve())
    else:
        replay(args.output.resolve(), args.replayer.resolve(), args.repeats, args.warmup)


if __name__ == "__main__":
    main()
