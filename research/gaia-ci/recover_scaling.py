#!/usr/bin/env python3
"""Recover only the known literal newline in run 46240714673's CSV headers."""
import argparse
import hashlib
import json
from pathlib import Path
import shutil

HEADER = b"frame,measurement,workers,repetition,baseline_ms,snapshot_ms,publication_ms"

def recover(raw):
    broken = HEADER + b"\\n"
    if raw.startswith(broken):
        payload = raw[len(broken):]
        # The first record must be the original frame-zero publication sample.
        if not payload.startswith(b"0,publish_only,0,0,,,"):
            raise ValueError("unexpected first record")
        return HEADER + b"\n" + payload
    raise ValueError("input does not have the exact pinned header defect")

def main():
    p = argparse.ArgumentParser()
    p.add_argument("source",type=Path)
    p.add_argument("destination",type=Path)
    args=p.parse_args()
    args.destination.mkdir(parents=True,exist_ok=False)
    manifest=[]
    for n in (4,8,12):
        for sim in (1,2):
            stem=f"grid{n}_sim{sim}"
            name=stem+"_scaling.csv"
            raw=(args.source/name).read_bytes()
            fixed=recover(raw)
            (args.destination/name).write_bytes(fixed)
            shutil.copyfile(args.source/(stem+".log"),args.destination/(stem+".log"))
            manifest.append({"file":name,"original_sha256":hashlib.sha256(raw).hexdigest(),
                             "recovered_sha256":hashlib.sha256(fixed).hexdigest(),
                             "change":"replace exact header literal backslash-n with newline; payload unchanged"})
    (args.destination/"recovery-manifest.json").write_text(json.dumps(manifest,indent=2)+"\n")

if __name__=="__main__":
    main()
