#!/usr/bin/env python3
import json
import html
import datetime as dt
import logging
import os
import re
import sqlite3
import stat
import time
import subprocess
import tempfile
import urllib.request
import uuid
from pathlib import Path
from urllib.parse import urlparse

STATUS_URL = "http://127.0.0.1:8000/status-json.xsl"
PUBLIC_ICECAST_MOUNT = "/green-test.mp3"
MAP_PATH = Path("/opt/swr-radio/cache/playlist-nowplaying-map.json")
RELEASE_METADATA_MAP_PATH = Path("/opt/swr-radio/cache/release-metadata-map.json")

STATE_PATH = Path("/opt/swr-radio/cache/now-playing-state.json")
DURATION_CACHE_PATH = Path("/opt/swr-radio/cache/track-duration-cache.json")
TRANSMISSION_LOG_PATH = Path("/opt/swr-radio/cache/transmission-log.json")
PLAY_HISTORY_STATE_PATH = Path("/opt/swr-radio/cache/play-history-spool/.current-state")
PLAY_HISTORY_SPOOL_PATH = Path("/opt/swr-radio/cache/play-history-spool")
PLAY_HISTORY_DATABASE_PATH = Path("/opt/swr-radio/data/play-history.sqlite3")

PUBLIC_ROOT = Path("/home/mdk/web/radio.mdkband.com/public_html")
OUT_PATH = PUBLIC_ROOT / "now-playing.json"
COVERS_DIR = PUBLIC_ROOT / "covers"

STATION_NAME = "MDK Space Radio"
CROSSFADE_DURATION_SECONDS = 10.0
STREAM_LATENCY_ESTIMATE_SECONDS = 3.0
TRACK_STARTED_AT_SEMANTICS = "incoming_track_crossfade_start"
PLAY_EVENT_MAX_AGE_SECONDS = 3600.0
PLAY_EVENT_FUTURE_TOLERANCE_SECONDS = 5.0
LOGGER = logging.getLogger(__name__)
EMPTY_RELEASE_METADATA = {
    "release_text": "",
    "release_text_source": None,
    "release_text_source_url": None,
    "release_text_fragments": [],
    "producer_codes": [],
    "producer_profile": None,
    "producer_label": None,
}
WAVEFORM_SIDECAR_PATH_RE = re.compile(r"^/waveforms/(MDK\d{3}-D\d{2}-T\d{2})\.json$")


def waveform_sidecar_url(value, track_id):
    """Accept only the catalog's canonical local JSON sidecar contract."""
    if not isinstance(value, str) or not isinstance(track_id, str):
        return None
    match = WAVEFORM_SIDECAR_PATH_RE.fullmatch(value)
    return value if match and match.group(1) == track_id else None


def icecast_sources(status):
    """Normalize Icecast's object-or-array source representation."""
    if not isinstance(status, dict) or not isinstance(status.get("icestats"), dict):
        raise ValueError("Icecast status is missing icestats")
    sources = status["icestats"].get("source")
    if isinstance(sources, dict):
        return [sources]
    if isinstance(sources, list) and all(isinstance(source, dict) for source in sources):
        return sources
    if sources is None:
        return []
    raise ValueError("Icecast source must be an object, array, or null")


def select_public_icecast_source(status):
    """Select only the canonical public mount; never rely on source ordering."""
    for source in icecast_sources(status):
        listenurl = source.get("listenurl")
        mount = source.get("mount")
        path = urlparse(str(listenurl)).path if listenurl else str(mount or "")
        if path.rstrip("/") == PUBLIC_ICECAST_MOUNT:
            return source
    raise ValueError(f"Icecast public mount {PUBLIC_ICECAST_MOUNT} is not active")


def pure_url(value):
    """Unwrap an accidental Markdown HTTP(S) link before public publication."""
    if not isinstance(value, str):
        return value
    stripped = value.strip()
    marker = "]" + "("
    if not (stripped.startswith("[") and marker in stripped and stripped.endswith(")")):
        return value
    target = stripped.partition(marker)[2][:-1].strip()
    parsed = urlparse(target)
    if parsed.scheme in ("http", "https") and parsed.netloc:
        return target
    return None


def pure_url_fields(record):
    """Return a copy whose URL fields cannot retain accidental Markdown syntax."""
    return {
        key: pure_url(value) if key.endswith("_url") else value
        for key, value in record.items()
    }


def fetch_json(url, timeout=10):
    with urllib.request.urlopen(url, timeout=timeout) as r:
        return json.loads(r.read().decode("utf-8"))

def safe_ext_from_url(url):
    lower = (url or "").lower()
    for ext in [".jpg", ".jpeg", ".png", ".webp"]:
        if ext in lower:
            return ".jpg" if ext == ".jpeg" else ext
    return ".jpg"


MAX_COVER_BYTES = 32 * 1024 * 1024
MIN_COVER_BYTES = 32
COVER_FORMATS = {
    ".jpg": ("JPEG", b"\xff\xd8\xff"),
    ".jpeg": ("JPEG", b"\xff\xd8\xff"),
    ".png": ("PNG", b"\x89PNG\r\n\x1a\n"),
    ".webp": ("WEBP", b"RIFF"),
}
COVER_MIME_FORMATS = {
    "image/jpeg": "JPEG",
    "image/jpg": "JPEG",
    "image/png": "PNG",
    "image/webp": "WEBP",
}


def valid_cover_image(path, expected_ext):
    """Check size, file signature, and a full ImageMagick decode."""
    expected = COVER_FORMATS.get(expected_ext.lower())
    if expected is None:
        return False
    try:
        metadata = Path(path).lstat()
        if not stat.S_ISREG(metadata.st_mode) or not MIN_COVER_BYTES <= metadata.st_size <= MAX_COVER_BYTES:
            return False
        with Path(path).open("rb") as image:
            header = image.read(12)
        image_format, signature = expected
        if not header.startswith(signature):
            return False
        if image_format == "WEBP" and header[8:12] != b"WEBP":
            return False
        result = subprocess.run(
            [
                "identify", "-limit", "memory", "128MiB", "-limit", "map", "256MiB",
                "-limit", "disk", "256MiB", "-regard-warnings", "-format", "%m %w %h\n",
                str(path),
            ],
            capture_output=True,
            text=True,
            timeout=10,
            check=False,
        )
        if result.returncode != 0:
            return False
        fields = result.stdout.strip().split()
        if len(fields) != 3 or fields[0].upper() != image_format:
            return False
        width, height = int(fields[1]), int(fields[2])
        return 0 < width <= 16384 and 0 < height <= 16384
    except (OSError, ValueError, subprocess.SubprocessError):
        return False


def download_if_missing(url, dest):
    """Download and validate a cover before atomically publishing it."""
    if not url:
        return False
    dest = Path(dest)
    expected = COVER_FORMATS.get(dest.suffix.lower())
    if expected is None:
        return False
    if dest.exists() and valid_cover_image(dest, dest.suffix):
        return True

    temporary = None
    try:
        req = urllib.request.Request(url, headers={"User-Agent": "MDK-Space-Radio/1.0"})
        with urllib.request.urlopen(req, timeout=30) as r:
            status = getattr(r, "status", None)
            if status is None:
                status = r.getcode()
            if status is None or not 200 <= status < 300:
                return False
            content_length = r.headers.get("Content-Length")
            expected_length = None
            if content_length is not None:
                try:
                    expected_length = int(content_length)
                except (TypeError, ValueError):
                    return False
                if expected_length < MIN_COVER_BYTES or expected_length > MAX_COVER_BYTES:
                    return False
            content_type = r.headers.get("Content-Type", "").split(";", 1)[0].strip().lower()
            mime_format = COVER_MIME_FORMATS.get(content_type)
            if content_type.startswith("image/") and mime_format != expected[0]:
                return False

            dest.parent.mkdir(parents=True, exist_ok=True)
            with tempfile.NamedTemporaryFile(
                mode="wb", dir=dest.parent, prefix=f".{dest.name}.", suffix=".part", delete=False
            ) as image:
                temporary = Path(image.name)
                total = 0
                while True:
                    chunk = r.read(64 * 1024)
                    if not chunk:
                        break
                    total += len(chunk)
                    if total > MAX_COVER_BYTES:
                        return False
                    image.write(chunk)
                if total < MIN_COVER_BYTES or (expected_length is not None and total != expected_length):
                    return False
                image.flush()
                os.fsync(image.fileno())

        if not valid_cover_image(temporary, dest.suffix):
            return False

        # Preserve a valid file if another updater instance published it meanwhile.
        if dest.exists() and valid_cover_image(dest, dest.suffix):
            return True

        os.chmod(temporary, 0o644)
        os.replace(temporary, dest)
        temporary = None
        return True
    except Exception:
        return False
    finally:
        if temporary is not None:
            try:
                temporary.unlink(missing_ok=True)
            except OSError:
                pass

def normalize_title(title):
    title = title or ""
    title = html.unescape(title)
    title = title.replace("—", "-")
    title = title.replace("–", "-")
    title = re.sub(r"\s+", " ", title).strip()
    return title

def candidate_keys(icecast_title):
    t = normalize_title(icecast_title)
    candidates = [t]

    if t.startswith("MDK - "):
        candidates.append(t[len("MDK - "):])

    candidates.append(t.replace("MDK - MDK - ", "MDK - "))
    candidates.append(t.replace("MDK - MDK | ", "MDK - "))

    return list(dict.fromkeys(candidates))


def resolve_track(metadata_map, icecast_title):
    """Resolve production labels exactly before attempting normalized compatibility aliases."""
    for key in candidate_keys(icecast_title):
        if key in metadata_map:
            return key, metadata_map[key]

    normalized_map = {}
    ambiguous = set()
    for key, value in metadata_map.items():
        normalized_key = normalize_title(key)
        if normalized_key in normalized_map:
            ambiguous.add(normalized_key)
        else:
            normalized_map[normalized_key] = (key, value)

    for key in candidate_keys(icecast_title):
        normalized_key = normalize_title(key)
        if normalized_key not in ambiguous and normalized_key in normalized_map:
            return normalized_map[normalized_key]
    return None, None

def read_json_file(path, default):
    try:
        if path.exists():
            return json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        pass
    return default

def load_release_metadata_map():
    try:
        data = json.loads(RELEASE_METADATA_MAP_PATH.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
        raise ValueError("release metadata map is not an object")
    except FileNotFoundError:
        LOGGER.warning("Release metadata map is missing: %s", RELEASE_METADATA_MAP_PATH)
    except Exception as error:
        LOGGER.warning("Release metadata map is unavailable: %s", error)
    return {}

def release_metadata_fields(release_metadata_map, release_id):
    item = release_metadata_map.get(release_id)
    if not isinstance(item, dict):
        if release_id:
            LOGGER.warning("Release metadata is missing for %s", release_id)
        return dict(EMPTY_RELEASE_METADATA)
    return {
        "release_text": item.get("release_text") if isinstance(item.get("release_text"), str) else "",
        "release_text_source": item.get("release_text_source") if isinstance(item.get("release_text_source"), str) else None,
        "release_text_source_url": item.get("release_text_source_url") if isinstance(item.get("release_text_source_url"), str) else None,
        "release_text_fragments": item.get("release_text_fragments") if isinstance(item.get("release_text_fragments"), list) else [],
        "producer_codes": item.get("producer_codes") if isinstance(item.get("producer_codes"), list) else [],
        "producer_profile": item.get("producer_profile") if isinstance(item.get("producer_profile"), str) else None,
        "producer_label": item.get("producer_label") if isinstance(item.get("producer_label"), str) else None,
    }

def write_json_file(path, data):
    path.write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")


def atomic_write_json(path, data, mode=0o644):
    """Durably replace a JSON file without exposing a partially written value."""
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    temporary = None
    directory_fd = None
    try:
        handle = tempfile.NamedTemporaryFile(
            mode="w", encoding="utf-8", dir=path.parent, prefix=f".{path.name}.", delete=False
        )
        temporary = Path(handle.name)
        with handle:
            os.fchmod(handle.fileno(), mode)
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        os.replace(handle.name, path)
        temporary = None
        directory_fd = os.open(path.parent, os.O_RDONLY | getattr(os, "O_DIRECTORY", 0))
        os.fsync(directory_fd)
    finally:
        if directory_fd is not None:
            os.close(directory_fd)
        if temporary is not None:
            temporary.unlink(missing_ok=True)


def durable_publish_json(path, data, mode=0o644):
    """Prefer atomic replacement; retain service continuity if the parent ACL forbids rename."""
    try:
        atomic_write_json(path, data, mode)
        return "atomic_replace"
    except PermissionError:
        path = Path(path)
        if not path.exists() or not os.access(path, os.W_OK):
            raise
        with path.open("w", encoding="utf-8") as handle:
            os.fchmod(handle.fileno(), mode)
            json.dump(data, handle, ensure_ascii=False, indent=2)
            handle.write("\n")
            handle.flush()
            os.fsync(handle.fileno())
        return "durable_in_place_permission_fallback"


def utc_timestamp(value):
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        parsed = dt.datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if parsed.tzinfo is None:
        return None
    parsed = parsed.astimezone(dt.timezone.utc)
    return parsed.timestamp(), parsed.isoformat().replace("+00:00", "Z")


def valid_event_uid(value):
    if not isinstance(value, str) or len(value) > 128:
        return False
    boot_id, separator, counter = value.rpartition(":")
    if not separator or not counter.isascii() or not counter.isdigit() or int(counter) < 1:
        return False
    try:
        return str(uuid.UUID(boot_id)) == boot_id.lower()
    except (ValueError, AttributeError):
        return False


def validated_callback_event(event, track_id, now_ts, max_age=PLAY_EVENT_MAX_AGE_SECONDS):
    if not isinstance(event, dict) or event.get("track_id") != track_id:
        return None
    if not valid_event_uid(event.get("event_uid")):
        return None
    if event.get("detection_source") != "liquidsoap":
        return None
    parsed = utc_timestamp(event.get("started_at"))
    if parsed is None:
        return None
    started_at_unix, started_at = parsed
    age = now_ts - started_at_unix
    if age < -PLAY_EVENT_FUTURE_TOLERANCE_SECONDS or age > max_age:
        return None
    return {
        "event_uid": event["event_uid"],
        "track_id": track_id,
        "started_at": started_at,
        "started_at_unix": started_at_unix,
        "detection_source": "liquidsoap",
    }


def callback_event_candidates(track_id, now_ts, state_path, spool_dir, database_path):
    candidates = []

    state = read_json_file(Path(state_path), None)
    event = validated_callback_event(state, track_id, now_ts)
    if event:
        candidates.append((event["started_at_unix"], 3, "derived_state", event))

    try:
        spool_paths = list(Path(spool_dir).glob("*.json"))
    except OSError:
        spool_paths = []
    for path in spool_paths:
        raw = read_json_file(path, None)
        event = validated_callback_event(raw, track_id, now_ts)
        if event:
            candidates.append((event["started_at_unix"], 2, "spool", event))

    try:
        connection = sqlite3.connect(f"file:{Path(database_path)}?mode=ro", uri=True, timeout=1)
        connection.row_factory = sqlite3.Row
        try:
            row = connection.execute(
                """SELECT event_uid, track_id, started_at, detection_source
                   FROM play_events WHERE track_id = ? AND started_at >= ?
                   ORDER BY started_at DESC LIMIT 1""",
                (
                    track_id,
                    dt.datetime.fromtimestamp(now_ts - PLAY_EVENT_MAX_AGE_SECONDS, dt.timezone.utc)
                    .isoformat().replace("+00:00", "Z"),
                ),
            ).fetchone()
        finally:
            connection.close()
        event = validated_callback_event(dict(row) if row else None, track_id, now_ts)
        if event:
            candidates.append((event["started_at_unix"], 1, "sqlite", event))
    except (OSError, sqlite3.Error):
        pass

    return candidates


def find_recent_callback_event(
    track_id,
    now_ts,
    state_path=PLAY_HISTORY_STATE_PATH,
    spool_dir=PLAY_HISTORY_SPOOL_PATH,
    database_path=PLAY_HISTORY_DATABASE_PATH,
):
    candidates = callback_event_candidates(track_id, now_ts, state_path, spool_dir, database_path)
    if not candidates:
        return None
    _, _, origin, event = max(candidates, key=lambda item: (item[0], item[1]))
    event = dict(event)
    event["origin"] = origin
    return event


def reconcile_track_state(previous, current_key, track_id, callback_event, now_ts):
    previous = previous if isinstance(previous, dict) else {}
    if callback_event is not None:
        return {
            "current_key": current_key,
            "track_id": track_id,
            "event_uid": callback_event["event_uid"],
            "started_at_unix": callback_event["started_at_unix"],
            "started_at": callback_event["started_at"],
            "started_at_source": "play_history_callback",
        }
    if previous.get("current_key") == current_key and previous.get("track_id") == track_id:
        return previous
    started_at = time.strftime("%Y-%m-%dT%H:%M:%SZ", time.gmtime(now_ts))
    return {
        "current_key": current_key,
        "track_id": track_id,
        "event_uid": None,
        "started_at_unix": now_ts,
        "started_at": started_at,
        "started_at_source": "icecast_poll_fallback",
    }

def transmission_event(match, started_at_unix, started_at):
    return {
        "started_at": started_at,
        "started_at_unix": started_at_unix,
        "track_title": match.get("track_title"),
        "release_id": match.get("release_id"),
        "release_title": match.get("release_title"),
        "artist": match.get("artist"),
        "source_url": match.get("source_url"),
        "archive_details_url": match.get("archive_details_url"),
        "bandcamp_url": match.get("bandcamp_url"),
    }

def same_transmission_event(a, b):
    if a.get("source_url") and b.get("source_url"):
        return a.get("source_url") == b.get("source_url")
    return (
        a.get("track_title"),
        a.get("release_id"),
        a.get("release_title"),
    ) == (
        b.get("track_title"),
        b.get("release_id"),
        b.get("release_title"),
    )

def read_transmission_log():
    log = read_json_file(TRANSMISSION_LOG_PATH, [])
    if isinstance(log, list):
        return log
    return []

def append_transmission_event(match, started_at_unix, started_at):
    event = transmission_event(match, started_at_unix, started_at)
    log = read_transmission_log()

    if log and same_transmission_event(log[0], event):
        return log[:12]

    log = [event] + log
    log = log[:12]
    write_json_file(TRANSMISSION_LOG_PATH, log)
    return log

def ffprobe_duration_seconds(url):
    if not url:
        return None

    try:
        result = subprocess.run(
            [
                "ffprobe",
                "-v", "error",
                "-show_entries", "format=duration",
                "-of", "default=noprint_wrappers=1:nokey=1",
                url,
            ],
            capture_output=True,
            text=True,
            timeout=20,
        )
        value = result.stdout.strip()
        if not value:
            return None
        seconds = float(value)
        if seconds > 0:
            return round(seconds, 3)
    except Exception:
        return None

    return None

def get_duration(source_url):
    cache = read_json_file(DURATION_CACHE_PATH, {})
    if source_url in cache:
        return cache[source_url]

    duration = ffprobe_duration_seconds(source_url)
    if duration:
        cache[source_url] = duration
        write_json_file(DURATION_CACHE_PATH, cache)

    return duration

def format_seconds(seconds):
    if seconds is None:
        return None
    seconds = max(0, int(seconds))
    m, s = divmod(seconds, 60)
    h, m = divmod(m, 60)
    if h:
        return f"{h}:{m:02d}:{s:02d}"
    return f"{m}:{s:02d}"

def main():
    now = {
        "station": STATION_NAME,
        "ok": False,
        "transmission_log": read_transmission_log()[:12],
        "crossfade_duration_seconds": CROSSFADE_DURATION_SECONDS,
        "track_started_at_semantics": TRACK_STARTED_AT_SEMANTICS,
        "stream_latency_estimate_seconds": STREAM_LATENCY_ESTIMATE_SECONDS,
        "waveform_sidecar_url": None,
    }

    try:
        observed_ts = time.time()
        status = fetch_json(STATUS_URL)
        source = select_public_icecast_source(status)
        icecast_title = source.get("title") or ""

        now.update({
            "ok": True,
            "station": STATION_NAME,
            "icecast_title": icecast_title,
            "listeners": source.get("listeners"),
            "listener_peak": source.get("listener_peak"),
            "bitrate": source.get("bitrate"),
            "server_name": source.get("server_name") or STATION_NAME,
            "stream_url": "https:" + "//radio.mdkband.com/stream.mp3",
            "status_url": "https:" + "//radio.mdkband.com/status.json",
        })

        metadata_map = json.loads(MAP_PATH.read_text(encoding="utf-8"))
        release_metadata_map = load_release_metadata_map()
        matched_key, match = resolve_track(metadata_map, icecast_title)

        if match:
            now.update(pure_url_fields(match))
            now["station"] = STATION_NAME
            now["waveform_sidecar_url"] = waveform_sidecar_url(
                match.get("waveform_sidecar_url"), match.get("track_id")
            )

            release_id = match.get("release_id") or "unknown"
            now.update(pure_url_fields(release_metadata_fields(release_metadata_map, release_id)))
            cover_url = now.get("cover_url")
            ext = safe_ext_from_url(cover_url)
            cover_file = COVERS_DIR / f"{release_id}{ext}"

            if download_if_missing(cover_url, cover_file):
                now["local_cover_url"] = f"/covers/{cover_file.name}"
                now["absolute_cover_url"] = f"https:" + f"//radio.mdkband.com/covers/{cover_file.name}"
            elif cover_url:
                now["absolute_cover_url"] = cover_url

            previous_state = read_json_file(STATE_PATH, {})
            source_url = match.get("source_url")
            current_key = matched_key or icecast_title or source_url or ""
            track_id = match.get("track_id")
            callback_event = find_recent_callback_event(
                track_id,
                observed_ts,
                state_path=PLAY_HISTORY_STATE_PATH,
                spool_dir=PLAY_HISTORY_SPOOL_PATH,
                database_path=PLAY_HISTORY_DATABASE_PATH,
            ) if track_id else None
            state = reconcile_track_state(
                previous_state, current_key, track_id, callback_event, observed_ts
            )
            track_changed = (
                previous_state.get("current_key") != current_key
                or previous_state.get("track_id") != track_id
            )
            state_changed = state != previous_state
            if state_changed:
                atomic_write_json(STATE_PATH, state)
                LOGGER.info(
                    "now-playing start selected track_id=%s source=%s event_uid=%s",
                    track_id,
                    state.get("started_at_source"),
                    state.get("event_uid"),
                )
            if track_changed:
                now["transmission_log"] = append_transmission_event(
                    match, state["started_at_unix"], state["started_at"]
                )

            started_at_unix = float(state["started_at_unix"])
            if not now["transmission_log"]:
                now["transmission_log"] = append_transmission_event(
                    match,
                    started_at_unix,
                    state["started_at"],
                )

            duration = get_duration(source_url)
            generated_ts = time.time()
            elapsed = max(0, generated_ts - started_at_unix)
            progress_percent = None
            remaining = None

            if duration:
                progress_percent = min(100, max(0, (elapsed / duration) * 100))
                remaining = max(0, duration - elapsed)

            now.update({
                "track_started_at": state["started_at"],
                "track_started_at_unix": started_at_unix,
                "track_started_at_source": state["started_at_source"],
                "track_event_uid": state.get("event_uid"),
                "track_elapsed_seconds": round(elapsed, 3),
                "track_elapsed_display": format_seconds(elapsed),
                "track_duration_seconds": duration,
                "track_duration_display": format_seconds(duration),
                "track_remaining_seconds": round(remaining, 3) if remaining is not None else None,
                "track_remaining_display": format_seconds(remaining) if remaining is not None else None,
                "progress_percent": round(progress_percent, 2) if progress_percent is not None else None,
            })

        generated_ts = time.time()
        now["updated_at"] = dt.datetime.fromtimestamp(
            generated_ts, dt.timezone.utc
        ).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        now["generated_at_unix"] = generated_ts
        durable_publish_json(OUT_PATH, now)

    except Exception as e:
        now["error"] = str(e)
        generated_ts = time.time()
        now["updated_at"] = dt.datetime.fromtimestamp(
            generated_ts, dt.timezone.utc
        ).isoformat(timespec="milliseconds").replace("+00:00", "Z")
        now["generated_at_unix"] = generated_ts
        durable_publish_json(OUT_PATH, now)
        raise

if __name__ == "__main__":
    main()
