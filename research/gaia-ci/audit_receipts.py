#!/usr/bin/env python3
"""Independent exact-payload audit of Gaia probe receipts (no float tolerance)."""
import argparse
import csv
import json
from collections import Counter
from pathlib import Path

def parse(path):
    queries, faces = {}, {}
    current = None
    for row in csv.reader(path.read_text().splitlines()):
        tag = row[0]
        if tag in ("Q", "F"):
            n = 4 if tag == "Q" else 3
            key = tuple(row[:n])
            table = queries if tag == "Q" else faces
            if key in table:
                raise ValueError(f"{path}: duplicate {key}")
            current = (tuple(row[n:]), [])
            table[key] = current
        elif tag in ("VF", "EE", "L"):
            if current is None:
                raise ValueError(f"{path}: orphan payload")
            current[1].append(tuple(row))
        else:
            raise ValueError(f"{path}: unknown tag {tag}")
    for key, (header, rows) in list(queries.items()) + list(faces.items()):
        if int(header[-1]) != len(rows):
            raise ValueError(f"{path}: count mismatch {key}")
        for row in rows:
            expected = ("L", *key[1:]) if key[0] == "F" else (("EE", *key[1:]) if key[1] == "2" else ("VF", *key[1:]))
            if row[:len(expected)] != expected:
                raise ValueError(f"{path}: misassociated payload {key}")
    return queries, faces

def audit(a, b):
    aq, af = parse(a)
    bq, bf = parse(b)
    if aq.keys() != bq.keys() or af.keys() != bf.keys():
        raise ValueError("query or face domain mismatch")
    counts = Counter()
    for key, (header, rows) in aq.items():
        other, replay = bq[key]
        if header != other or Counter(rows) != Counter(replay):
            raise ValueError(f"payload mismatch {key}")
        counts["queries"] += 1
        counts["contacts"] += len(rows)
        if rows != replay:
            counts["order_" + key[1]] += 1
    if af != bf:
        raise ValueError("face summaries or indexed links differ")
    for key, (_, links) in af.items():
        for link in links:
            mesh, vertex, index = link[3:]
            contacts = aq[("Q", "0", mesh, vertex)][1]
            i = int(index)
            if not 0 <= i < len(contacts):
                raise ValueError(f"invalid face-link index {link}")
            if contacts[i][6:8] != key[1:]:
                raise ValueError(f"face-link target mismatch {link}")
            counts["links"] += 1
    counts["faces"] = len(af)
    return counts

def main():
    p = argparse.ArgumentParser()
    p.add_argument("directory", type=Path)
    p.add_argument("--prefix", default="compare_grid")
    p.add_argument("--canonical", action="store_true")
    args = p.parse_args()
    total = Counter()
    for n in (4, 8, 12):
        for sim in (1, 2):
            for frame in range(8):
                stem = f"{args.prefix}{n}_sim{sim}_{frame}"
                a = args.directory / (stem + "_baseline.txt")
                b = args.directory / (stem + "_kyoto.txt")
                c = audit(a, b)
                if c["order_0"] or (args.canonical and a.read_bytes() != b.read_bytes()):
                    raise ValueError(f"order contract failure {stem}")
                total.update(c)
                total["frames"] += 1
    print(json.dumps(dict(total), sort_keys=True))

if __name__ == "__main__":
    main()
