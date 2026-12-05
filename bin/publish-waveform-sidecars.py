#!/usr/bin/env python3
"""Safely publish validated mdk-waveform-v1 sidecars into radio static files.

This helper is deliberately track-ID driven: it never accepts arbitrary source
filenames and it never removes files from the public root.  Deployment remains
an explicit, separately authorized operation.
"""
import argparse
import json
import math
import os
import re
import tempfile
from pathlib import Path


TRACK_ID_RE = re.compile(r"^MDK\d{3}-D\d{2}-T\d{2}$")


def canonical_track_id(value):
    if not isinstance(value, str) or not TRACK_ID_RE.fullmatch(value):
        raise ValueError(f"Invalid canonical track ID: {value!r}")
    return value


def valid_series(value, column_count):
    return (
        isinstance(value, list)
        and len(value) == column_count
        and all(isinstance(item, (int, float)) and not isinstance(item, bool)
                and math.isfinite(item) and 0 <= item <= 1 for item in value)
    )


def validate_sidecar(payload, track_id):
    if not isinstance(payload, dict):
        return False
    if payload.get("schema") != "mdk-waveform-v1" or payload.get("schema_version") != 1:
        return False
    if payload.get("track_id") != track_id:
        return False
    duration = payload.get("duration_seconds")
    if not isinstance(duration, (int, float)) or isinstance(duration, bool) or not math.isfinite(duration) or duration <= 0:
        return False
    analysis = payload.get("analysis")
    if not isinstance(analysis, dict):
        return False
    column_count = analysis.get("column_count")
    if not isinstance(column_count, int) or isinstance(column_count, bool) or not 64 <= column_count <= 4096:
        return False
    return valid_series(payload.get("peaks"), column_count) and valid_series(payload.get("rms"), column_count)


def atomic_write_bytes(destination, data):
    destination.parent.mkdir(parents=True, exist_ok=True)
    fd, temporary_name = tempfile.mkstemp(prefix=f".{destination.name}.", dir=destination.parent)
    try:
        with os.fdopen(fd, "wb") as temporary:
            temporary.write(data)
            temporary.flush()
            os.fsync(temporary.fileno())
        os.chmod(temporary_name, 0o644)
        os.replace(temporary_name, destination)
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)


def publish_sidecar(source_root, public_root, track_id):
    track_id = canonical_track_id(track_id)
    source = Path(source_root) / f"{track_id}.json"
    if source.is_symlink() or not source.is_file():
        raise ValueError(f"Sidecar source must be a regular JSON file: {source}")
    raw = source.read_bytes()
    try:
        payload = json.loads(raw.decode("utf-8"))
    except (UnicodeDecodeError, json.JSONDecodeError) as exc:
        raise ValueError(f"Invalid JSON sidecar: {source}") from exc
    if not validate_sidecar(payload, track_id):
        raise ValueError(f"Invalid mdk-waveform-v1 sidecar for {track_id}: {source}")
    destination = Path(public_root) / "waveforms" / f"{track_id}.json"
    atomic_write_bytes(destination, raw)
    return destination


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--source-root", type=Path, required=True)
    parser.add_argument("--public-root", type=Path, required=True)
    parser.add_argument("--track-id", action="append", required=True)
    args = parser.parse_args()
    for track_id in dict.fromkeys(args.track_id):
        print(publish_sidecar(args.source_root, args.public_root, track_id))


if __name__ == "__main__":
    main()
