#!/usr/bin/env python3
"""Generate one compatible mdk-waveform-v1 sidecar (historical generator v1)."""

import argparse
import array
import hashlib
import importlib.util
import json
import math
import os
import re
import shutil
import subprocess
import sys
import tempfile
import urllib.parse
import urllib.request
from pathlib import Path


GENERATOR_NAME = "mdk-radio-waveform"
GENERATOR_VERSION = "1"
ALGORITHM = "pcm-s16le-window-peak-rms-v1"
SCHEMA = "mdk-waveform-v1"
SCHEMA_VERSION = 1
SAMPLE_RATE = 8000
PCM_FORMAT = "s16le"
COLUMN_COUNT = 800
FULL_SCALE = 32768
TRACK_ID_RE = re.compile(r"^(MDK\d{3})-D(\d{2})-T(\d{2})$")
RELEASE_ID_RE = re.compile(r"^MDK\d{3}$")
FFMPEG_VERSION_RE = re.compile(r"^ffmpeg version\s+(\d+)", re.IGNORECASE)


class GenerationError(RuntimeError):
    """Raised when a source cannot safely produce a valid sidecar."""


def load_publisher_validator():
    """Load the publication validator so generation uses the same final check."""
    path = Path(__file__).with_name("publish-waveform-sidecars.py")
    spec = importlib.util.spec_from_file_location("publish_waveform_sidecars", path)
    if spec is None or spec.loader is None:
        raise GenerationError(f"Unable to load sidecar validator: {path}")
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    return module


def validate_identity(track_id, release_id, disc_number, track_number):
    match = TRACK_ID_RE.fullmatch(track_id) if isinstance(track_id, str) else None
    if not match:
        raise ValueError(f"Invalid canonical track_id: {track_id!r}")
    if not isinstance(release_id, str) or not RELEASE_ID_RE.fullmatch(release_id):
        raise ValueError(f"Invalid release_id: {release_id!r}")
    if match.group(1) != release_id:
        raise ValueError("track_id release prefix must equal release_id")
    if isinstance(disc_number, bool) or not isinstance(disc_number, int) or not 1 <= disc_number <= 99:
        raise ValueError("disc_number must be an integer from 1 through 99")
    if isinstance(track_number, bool) or not isinstance(track_number, int) or not 1 <= track_number <= 99:
        raise ValueError("track_number must be an integer from 1 through 99")
    if int(match.group(2)) != disc_number or int(match.group(3)) != track_number:
        raise ValueError("track_id disc/track numbers must match the supplied values")


def parse_ffmpeg_major(executable):
    try:
        result = subprocess.run(
            [executable, "-version"], check=True, capture_output=True, text=True
        )
    except (OSError, subprocess.CalledProcessError) as exc:
        raise GenerationError(f"Unable to inspect FFmpeg at {executable!r}: {exc}") from exc
    first_line = result.stdout.splitlines()[0] if result.stdout else ""
    match = FFMPEG_VERSION_RE.match(first_line)
    if not match:
        raise GenerationError(f"Unrecognized FFmpeg version output: {first_line!r}")
    major = int(match.group(1))
    if major != 6:
        raise GenerationError(f"Historical v1 requires FFmpeg major 6; found {major}")
    return major


def stage_source(source_url=None, source_file=None, staging_dir=None):
    """Return a private staged copy and provenance URL, never writing beside input."""
    if bool(source_url) == bool(source_file):
        raise ValueError("Provide exactly one of source_url or source_file")
    staging_dir = Path(staging_dir)
    staged = staging_dir / "source.audio"
    if source_url:
        parsed = urllib.parse.urlparse(source_url)
        if parsed.scheme not in {"http", "https"} or not parsed.netloc:
            raise ValueError("source_url must be an absolute HTTP(S) URL")
        request = urllib.request.Request(source_url, headers={"User-Agent": "mdk-radio-waveform/1"})
        try:
            with urllib.request.urlopen(request, timeout=60) as response, staged.open("xb") as output:
                shutil.copyfileobj(response, output, length=1024 * 1024)
        except Exception as exc:
            staged.unlink(missing_ok=True)
            raise GenerationError(f"Unable to download source URL: {exc}") from exc
        return staged, source_url

    source_path = Path(source_file)
    if source_path.is_symlink() or not source_path.is_file():
        raise ValueError(f"source_file must be a regular non-symlink file: {source_path}")
    try:
        with source_path.open("rb") as source, staged.open("xb") as output:
            shutil.copyfileobj(source, output, length=1024 * 1024)
    except OSError as exc:
        staged.unlink(missing_ok=True)
        raise GenerationError(f"Unable to stage local source: {exc}") from exc
    return staged, None


def file_fingerprint(path):
    digest = hashlib.sha256()
    size = 0
    with Path(path).open("rb") as source:
        while True:
            chunk = source.read(1024 * 1024)
            if not chunk:
                break
            size += len(chunk)
            digest.update(chunk)
    return size, digest.hexdigest()


def probe_source(source_path, ffprobe="ffprobe"):
    command = [
        ffprobe, "-v", "error", "-select_streams", "a:0",
        "-show_entries", "format=duration:stream=codec_name,channels,sample_rate",
        "-of", "json", str(source_path),
    ]
    try:
        result = subprocess.run(command, check=True, capture_output=True, text=True)
        payload = json.loads(result.stdout)
    except (OSError, subprocess.CalledProcessError, json.JSONDecodeError) as exc:
        raise GenerationError(f"ffprobe failed for staged source: {exc}") from exc
    streams = payload.get("streams") or []
    fmt = payload.get("format") or {}
    if not streams:
        raise GenerationError("Source has no audio stream 0")
    stream = streams[0]
    try:
        duration = float(fmt["duration"])
        channels = int(stream["channels"])
        sample_rate = int(stream["sample_rate"])
        codec = str(stream["codec_name"])
    except (KeyError, TypeError, ValueError) as exc:
        raise GenerationError("ffprobe did not provide duration/audio stream metadata") from exc
    if not math.isfinite(duration) or duration <= 0 or channels <= 0 or sample_rate <= 0 or not codec:
        raise GenerationError("ffprobe returned invalid duration/audio stream metadata")
    return {
        "duration_seconds": duration,
        "codec": codec,
        "channels": channels,
        "sample_rate_hz": sample_rate,
    }


def decode_to_pcm(source_path, pcm_path, ffmpeg="ffmpeg"):
    command = [
        ffmpeg, "-hide_banner", "-nostdin", "-y", "-i", str(source_path),
        "-map", "0:a:0", "-ac", "1", "-ar", str(SAMPLE_RATE),
        "-f", PCM_FORMAT, "-acodec", "pcm_s16le", str(pcm_path),
    ]
    try:
        subprocess.run(command, check=True, capture_output=True, text=True)
    except (OSError, subprocess.CalledProcessError) as exc:
        detail = getattr(exc, "stderr", None)
        suffix = f": {detail[-2000:]!r}" if detail else ""
        raise GenerationError(f"FFmpeg decode failed{suffix}") from exc
    if not Path(pcm_path).is_file():
        raise GenerationError("FFmpeg reported success without producing PCM output")


def load_s16le_samples(pcm_path):
    pcm_path = Path(pcm_path)
    byte_count = pcm_path.stat().st_size
    if byte_count % 2:
        raise GenerationError(f"PCM s16le byte count is odd: {byte_count}")
    samples = array.array("h")
    if samples.itemsize != 2:
        raise GenerationError(f"Native short width is {samples.itemsize} bytes; expected 2")
    with pcm_path.open("rb") as source:
        samples.frombytes(source.read())
    if sys.byteorder != "little":
        samples.byteswap()
    if len(samples) < COLUMN_COUNT:
        raise GenerationError(
            f"PCM has {len(samples)} samples; at least {COLUMN_COUNT} are required "
            "for 800 non-empty windows"
        )
    return samples


def window_statistics(samples):
    """Return exact integer statistics for the historical floor-partition windows."""
    sample_count = len(samples)
    if sample_count < COLUMN_COUNT:
        raise ValueError(f"Need at least {COLUMN_COUNT} samples, got {sample_count}")
    windows = []
    for index in range(COLUMN_COUNT):
        start = index * sample_count // COLUMN_COUNT
        end = (index + 1) * sample_count // COLUMN_COUNT
        window = samples[start:end]
        if not window:
            raise ValueError(f"Window {index} is empty for {sample_count} samples")
        windows.append({
            "sample_count": len(window),
            "peak_abs": max(abs(int(sample)) for sample in window),
            "sum_squares": sum(int(sample) * int(sample) for sample in window),
        })
    return windows


def arrays_from_window_statistics(windows):
    if len(windows) != COLUMN_COUNT:
        raise ValueError(f"Expected {COLUMN_COUNT} window statistics, got {len(windows)}")
    peaks, rms = [], []
    for index, window in enumerate(windows):
        count = window.get("sample_count")
        peak_abs = window.get("peak_abs")
        sum_squares = window.get("sum_squares")
        if (isinstance(count, bool) or not isinstance(count, int) or count <= 0
                or isinstance(peak_abs, bool) or not isinstance(peak_abs, int) or not 0 <= peak_abs <= 32768
                or isinstance(sum_squares, bool) or not isinstance(sum_squares, int) or sum_squares < 0):
            raise ValueError(f"Invalid integer statistics for window {index}")
        peaks.append(round(peak_abs / FULL_SCALE, 4))
        rms.append(round(math.sqrt(sum_squares / count) / FULL_SCALE, 4))
    return peaks, rms


def waveform_arrays(samples):
    return arrays_from_window_statistics(window_statistics(samples))


def build_sidecar(*, track_id, release_id, disc_number, track_number,
                  stream_url, source_kind, fingerprint, source_metadata,
                  duration_seconds, samples, ffmpeg_major):
    return build_sidecar_from_window_statistics(
        track_id=track_id, release_id=release_id, disc_number=disc_number,
        track_number=track_number, stream_url=stream_url, source_kind=source_kind,
        fingerprint=fingerprint, source_metadata=source_metadata,
        duration_seconds=duration_seconds,
        windows=window_statistics(samples), ffmpeg_major=ffmpeg_major,
    )


def build_sidecar_from_window_statistics(*, track_id, release_id, disc_number,
                                          track_number, stream_url, source_kind,
                                          fingerprint, source_metadata,
                                          duration_seconds, windows, ffmpeg_major):
    validate_identity(track_id, release_id, disc_number, track_number)
    if isinstance(duration_seconds, bool) or not isinstance(duration_seconds, (int, float)):
        raise ValueError("duration_seconds must be numeric")
    duration_seconds = float(duration_seconds)
    if not math.isfinite(duration_seconds) or duration_seconds <= 0:
        raise ValueError("duration_seconds must be finite and greater than zero")
    peaks, rms = arrays_from_window_statistics(windows)
    peak_p95 = sorted(peaks)[math.floor(0.95 * COLUMN_COUNT)]
    payload = {
        "schema": SCHEMA,
        "schema_version": SCHEMA_VERSION,
        "track_id": track_id,
        "release_id": release_id,
        "disc_number": disc_number,
        "track_number": track_number,
        "duration_seconds": duration_seconds,
        "source": {
            "kind": source_kind,
            "sha256": fingerprint[1],
            "size_bytes": fingerprint[0],
            "stream_url": stream_url,
            "codec": source_metadata["codec"],
            "channels": source_metadata["channels"],
            "sample_rate_hz": source_metadata["sample_rate_hz"],
        },
        "analysis": {
            "channel_policy": "ffmpeg-default-mono-mixdown-v1",
            "analysis_sample_rate_hz": SAMPLE_RATE,
            "pcm_format": PCM_FORMAT,
            "column_count": COLUMN_COUNT,
            "normalization": {
                "method": "absolute-full-scale-pcm-v1",
                "peak_max": max(peaks),
                "peak_p95": peak_p95,
            },
        },
        "peaks": peaks,
        "rms": rms,
        "generator": {
            "name": GENERATOR_NAME,
            "version": GENERATOR_VERSION,
            "algorithm": ALGORITHM,
            "ffmpeg_major": ffmpeg_major,
        },
    }
    validator = load_publisher_validator()
    if not validator.validate_sidecar(payload, track_id):
        raise GenerationError(f"Generated payload failed publication validation for {track_id}")
    return payload


def write_json_exclusive_atomic(output_path, payload):
    """Atomically install complete JSON without replacing any existing path."""
    destination = Path(output_path).expanduser()
    destination.parent.mkdir(parents=True, exist_ok=True)
    if os.path.lexists(destination):
        raise FileExistsError(f"Refusing to overwrite existing output: {destination}")
    encoded = (json.dumps(payload, ensure_ascii=False, separators=(",", ":")) + "\n").encode("utf-8")
    fd, temporary_name = tempfile.mkstemp(prefix=f".{destination.name}.", dir=destination.parent)
    try:
        with os.fdopen(fd, "wb") as temporary:
            temporary.write(encoded)
            temporary.flush()
            os.fsync(temporary.fileno())
        os.chmod(temporary_name, 0o644)
        # A hard link is atomic and fails if destination was created concurrently.
        os.link(temporary_name, destination)
        directory_fd = os.open(destination.parent, os.O_RDONLY)
        try:
            os.fsync(directory_fd)
        finally:
            os.close(directory_fd)
    finally:
        if os.path.exists(temporary_name):
            os.unlink(temporary_name)
    return destination


def generate(args):
    validate_identity(args.track_id, args.release_id, args.disc_number, args.track_number)
    output = Path(args.output).expanduser()
    if os.path.lexists(output):
        raise FileExistsError(f"Refusing to overwrite existing output: {output}")
    ffmpeg_major = parse_ffmpeg_major(args.ffmpeg)
    with tempfile.TemporaryDirectory(prefix="mdk-radio-waveform-") as temporary:
        staging_dir = Path(temporary)
        staged_source, stream_url = stage_source(
            source_url=args.source_url, source_file=args.source_file,
            staging_dir=staging_dir,
        )
        fingerprint = file_fingerprint(staged_source)
        source_metadata = probe_source(staged_source, args.ffprobe)
        duration = args.duration_seconds if args.duration_seconds is not None else source_metadata["duration_seconds"]
        pcm_path = staging_dir / "analysis.s16le"
        decode_to_pcm(staged_source, pcm_path, args.ffmpeg)
        samples = load_s16le_samples(pcm_path)
        if stream_url:
            hostname = (urllib.parse.urlparse(stream_url).hostname or "").lower()
            source_kind = "internet-archive-mp3" if hostname == "archive.org" or hostname.endswith(".archive.org") else "remote-audio"
        else:
            source_kind = "local-file"
        payload = build_sidecar(
            track_id=args.track_id, release_id=args.release_id,
            disc_number=args.disc_number, track_number=args.track_number,
            stream_url=stream_url, source_kind=source_kind,
            fingerprint=fingerprint, source_metadata=source_metadata,
            duration_seconds=duration, samples=samples,
            ffmpeg_major=ffmpeg_major,
        )
        destination = write_json_exclusive_atomic(output, payload)
    return destination


def make_parser():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--track-id", required=True)
    parser.add_argument("--release-id", required=True)
    parser.add_argument("--disc-number", required=True, type=int)
    parser.add_argument("--track-number", required=True, type=int)
    source = parser.add_mutually_exclusive_group(required=True)
    source.add_argument("--source-url")
    source.add_argument("--source-file", type=Path)
    parser.add_argument(
        "--duration-seconds", type=float,
        help="Explicit authoritative metadata duration; default is source ffprobe format.duration (historical v1)",
    )
    parser.add_argument("--output", required=True, type=Path)
    parser.add_argument("--ffmpeg", default="ffmpeg")
    parser.add_argument("--ffprobe", default="ffprobe")
    return parser


def main(argv=None):
    args = make_parser().parse_args(argv)
    try:
        print(generate(args))
    except (GenerationError, OSError, ValueError) as exc:
        print(f"error: {exc}", file=sys.stderr)
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
