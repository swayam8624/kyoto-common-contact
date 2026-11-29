#!/usr/bin/env python3
"""Check complete paired Gaia scaling receipts; report descriptive timings only."""
import argparse
import csv
import json
import math
import statistics
from pathlib import Path

def positive(row, key):
    x = float(row[key])
    if not math.isfinite(x) or x <= 0:
        raise ValueError(f"invalid timing: {key}={x}")
    return x

def main():
    parser = argparse.ArgumentParser()
    parser.add_argument("directory", type=Path)
    args = parser.parse_args()
    expected = {(f,w,r) for f in range(8) for w in (1,2,4,8) for r in range(4)}
    summary = []
    for n in (4,8,12):
        for sim in (1,2):
            stem = f"grid{n}_sim{sim}"
            rows, publication = {}, {}
            with (args.directory / (stem+"_scaling.csv")).open(newline="") as fh:
                for row in csv.DictReader(fh):
                    f,w,r = (int(row[k]) for k in ("frame","workers","repetition"))
                    if row["measurement"] == "publish_only":
                        if f not in range(8) or f in publication or w or r or row["baseline_ms"] or row["snapshot_ms"]:
                            raise ValueError(f"{stem}: invalid publication row")
                        publication[f] = positive(row,"publication_ms")
                    elif row["measurement"] == "matched_query":
                        key = (f,w,r)
                        if key not in expected or key in rows or row["publication_ms"]:
                            raise ValueError(f"{stem}: invalid paired row {key}")
                        rows[key] = (positive(row,"baseline_ms"),positive(row,"snapshot_ms"))
                    else:
                        raise ValueError(f"{stem}: unknown measurement")
            if set(rows) != expected or set(publication) != set(range(8)):
                raise ValueError(f"{stem}: incomplete scaling receipts")
            log = (args.directory/(stem+".log")).read_text().splitlines()
            for f in range(8):
                if log.count(f"frame {f} geometry epoch guards passed") != 1:
                    raise ValueError(f"{stem}: missing/duplicate epoch guard check at {f}")
                for w in (1,2,4,8):
                    if log.count(f"frame {f} workers {w} baseline and snapshot parity 1") != 1:
                        raise ValueError(f"{stem}: missing/duplicate parity at {f},{w}")
            for w in (1,2,4,8):
                pairs = [v for k,v in rows.items() if k[1]==w]
                ratios = [a/b for a,b in pairs]
                summary.append({
                    "fixture":stem, "workers":w, "pairs":len(pairs),
                    "baseline_median_ms":statistics.median(a for a,b in pairs),
                    "snapshot_median_ms":statistics.median(b for a,b in pairs),
                    "paired_geomean_baseline_over_snapshot":math.exp(statistics.mean(map(math.log,ratios))),
                    "publication_median_ms":statistics.median(publication.values()),
                })
    print(json.dumps({"scope":"fixed geometry, parallel EE only, serial VF/FV, includes worker launch, excludes capture/selection/publication/BVH from paired timings; not full solver","paired_trials":768,"parity_configurations":192,"publication_samples":48,"summary":summary},indent=2))

if __name__ == "__main__":
    main()
