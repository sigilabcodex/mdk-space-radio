#!/usr/bin/env python3

import json
import os
import re
import subprocess
import tempfile
import unicodedata
from difflib import SequenceMatcher
from pathlib import Path

ROOT = Path("/opt/swr-radio")
TRACK_DIR = ROOT / "emergency/tracks"
MAP_FILE = ROOT / "cache/playlist-nowplaying-map.json"
OUT_FILE = ROOT / "cache/emergency-local-enriched.m3u"
REPORT_FILE = ROOT / "cache/emergency-local-match-report.json"


def norm(value):
    value = unicodedata.normalize("NFKD", str(value or ""))
    value = "".join(c for c in value if not unicodedata.combining(c))
    value = value.casefold()
    return " ".join(re.sub(r"[^a-z0-9]+", " ", value).split())


def clean_album(value):
    # Ejemplo: "102: In the wrong place..." -> "In the wrong place..."
    return re.sub(r"^\s*(?:mdk)?\s*\d+\s*[:\-]\s*", "", str(value or ""),
                  flags=re.I).strip()


def ffprobe(path):
    proc = subprocess.run(
        [
            "/usr/bin/ffprobe",
            "-v", "error",
            "-show_entries",
            "format=duration:format_tags=artist,album,album_artist,title,track,tracknumber",
            "-of", "json",
            str(path),
        ],
        capture_output=True,
        text=True,
        check=True,
    )

    fmt = json.loads(proc.stdout).get("format", {})
    tags = {
        str(k).casefold(): str(v)
        for k, v in fmt.get("tags", {}).items()
    }

    track_number = (
        tags.get("track")
        or tags.get("tracknumber")
        or ""
    ).split("/", 1)[0].strip()

    return {
        "artist": tags.get("artist") or tags.get("album_artist") or "MDK",
        "album": tags.get("album", ""),
        "title": tags.get("title", ""),
        "track_number": track_number,
        "duration": float(fmt.get("duration") or 0),
    }


def score(local, remote):
    title = SequenceMatcher(
        None,
        norm(local["title"]),
        norm(remote.get("track_title")),
    ).ratio()

    album = SequenceMatcher(
        None,
        norm(clean_album(local["album"])),
        norm(remote.get("release_title")),
    ).ratio()

    local_track = norm(local["track_number"])
    remote_track = norm(remote.get("track_number"))

    number = (
        1.0
        if local_track and remote_track and local_track == remote_track
        else 0.0
    )

    return title * 0.70 + album * 0.25 + number * 0.05


def esc(value):
    return (
        str(value or "")
        .replace("\\", "\\\\")
        .replace('"', '\\"')
        .replace("\r", " ")
        .replace("\n", " ")
    )


def write_atomic(path, text):
    fd, tmp = tempfile.mkstemp(prefix=f".{path.name}.", dir=path.parent)
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as handle:
            handle.write(text)
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(tmp, path)
    finally:
        if os.path.exists(tmp):
            os.unlink(tmp)


mapping = json.loads(MAP_FILE.read_text(encoding="utf-8"))

candidates = [
    {
        "display_title": display_title,
        **metadata,
    }
    for display_title, metadata in mapping.items()
]

mp3_files = sorted(TRACK_DIR.glob("*.mp3"))

if not mp3_files:
    raise SystemExit(f"ERROR: no hay MP3 en {TRACK_DIR}")

lines = ["#EXTM3U"]
report = []

for path in mp3_files:
    local = ffprobe(path)

    ranked = sorted(
        (
            (score(local, candidate), candidate)
            for candidate in candidates
        ),
        key=lambda row: row[0],
        reverse=True,
    )

    best_score, best = ranked[0]
    second_score = ranked[1][0] if len(ranked) > 1 else 0.0
    margin = best_score - second_score

    matched = best_score >= 0.74 and margin >= 0.025

    if matched:
        display_title = best["display_title"]
        artist = best.get("artist") or local["artist"] or "MDK"
        album = best.get("release_title") or local["album"]
        comment = (
            best.get("archive_details_url")
            or best.get("archive_item_url")
            or ""
        )
        track_id = best.get("track_id", "")
        release_id = best.get("release_id", "")
        source_url = best.get("source_url", "")
        status = "matched"
    else:
        display_title = local["title"] or path.stem
        artist = local["artist"] or "MDK"
        album = local["album"]
        comment = ""
        track_id = ""
        release_id = ""
        source_url = ""
        status = "ambiguous" if best_score >= 0.74 else "unmatched"

    duration = max(1, round(local["duration"]))

    fields = {
        "title": display_title,
        "artist": artist,
        "album": album,
        "comment": comment,
        "track_id": track_id,
        "release_id": release_id,
        "source_url": source_url,
    }

    annotation = ",".join(
        f'{key}="{esc(value)}"'
        for key, value in fields.items()
        if value
    )

    lines.append(f"#EXTINF:{duration},{esc(display_title)}")
    lines.append(f"annotate:{annotation}:{path}")

    report.append({
        "file": str(path),
        "local_title": local["title"],
        "local_album": local["album"],
        "local_track_number": local["track_number"],
        "duration": local["duration"],
        "status": status,
        "score": round(best_score, 4),
        "margin": round(margin, 4),
        "candidate_title": best.get("display_title"),
        "track_id": track_id,
        "release_id": release_id,
        "cover_url": best.get("cover_url") if matched else None,
    })

summary = {
    "total": len(report),
    "matched": sum(r["status"] == "matched" for r in report),
    "ambiguous": sum(r["status"] == "ambiguous" for r in report),
    "unmatched": sum(r["status"] == "unmatched" for r in report),
    "tracks": report,
}

write_atomic(OUT_FILE, "\n".join(lines) + "\n")
write_atomic(
    REPORT_FILE,
    json.dumps(summary, ensure_ascii=False, indent=2) + "\n",
)

print(f"Playlist:  {OUT_FILE}")
print(f"Reporte:   {REPORT_FILE}")
print(f"Total:     {summary['total']}")
print(f"Matched:   {summary['matched']}")
print(f"Ambiguous: {summary['ambiguous']}")
print(f"Unmatched: {summary['unmatched']}")
