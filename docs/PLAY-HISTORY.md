# MDK Space Radio play history

This subsystem records source-track starts from the selected GREEN music source
in SQLite and generates a static statistics report. GREEN's Liquidsoap
callback writes events to the spool; the consumer and report services process
them separately. BLUE has no history callback while retained for rollback.

## Runtime and generated paths

The runtime paths are:

```text
/opt/swr-radio/data/play-history.sqlite3
/opt/swr-radio/data/play-history.sqlite3-wal
/opt/swr-radio/data/play-history.sqlite3-shm
/opt/swr-radio/cache/play-history-spool/
```

The public outputs are:

```text
/home/mdk/web/radio.mdkband.com/public_html/stats/index.html
/home/mdk/web/radio.mdkband.com/public_html/stats/stats.json
```

These are runtime/generated data and must not be committed. Scripts, tests, templates, CSS, documentation, and systemd source units are versioned.

## Event format

One JSON object represents one source-track start:

```json
{
  "event_uid": "liquidsoap-boot-id:42",
  "track_id": "MDK100-D01-T07",
  "started_at": "2026-07-12T00:00:00Z",
  "observed_at": "2026-07-12T00:00:00Z",
  "detection_source": "liquidsoap"
}
```

`event_uid` is the idempotency key. Distinct event UIDs are always distinct plays, including consecutive plays of the same track. Events are never deduplicated by title, track, or URL.

## Recorder CLI

Synchronize a schema 1.0 catalog without recording an event:

```bash
bin/record-play-history.py \
  --database /tmp/play-history.sqlite3 \
  --manifest /tmp/mdk-radio-manifest-v1.json \
  --sync-only
```

Read one event from stdin:

```bash
printf '%s\n' '{"event_uid":"session:1","track_id":"MDK001-D01-T01","started_at":"2026-07-12T00:00:00Z"}' | \
  bin/record-play-history.py --database /tmp/play-history.sqlite3 \
  --manifest /tmp/mdk-radio-manifest-v1.json
```

Read from a file or a direct CLI argument:

```bash
bin/record-play-history.py --database /tmp/play-history.sqlite3 \
  --manifest /tmp/mdk-radio-manifest-v1.json --event-file /tmp/event.json

bin/record-play-history.py --database /tmp/play-history.sqlite3 \
  --manifest /tmp/mdk-radio-manifest-v1.json \
  --event-json '{"event_uid":"session:2","track_id":"MDK001-D01-T02","started_at":"2026-07-12T00:05:00Z"}'
```

Exit codes are `0` for success/idempotent duplicate, `2` for invalid input, `3` for storage failures, `4` for an unknown/non-radio-ready track, and `5` when spool consumption moved one or more invalid events to `failed/`.

## Atomic spool and retry

Spooling validates the event envelope, writes a temporary file in the spool directory, flushes it, and publishes it with `os.replace()`:

```bash
bin/record-play-history.py --spool \
  --spool-dir /tmp/play-history-spool --event-file /tmp/event.json
```

Consume root-level `*.json` files in lexical filename order:

```bash
bin/record-play-history.py --database /tmp/play-history.sqlite3 \
  --manifest /tmp/mdk-radio-manifest-v1.json \
  --spool-dir /tmp/play-history-spool --consume-spool
```

Files are removed only after a successful commit or an idempotent duplicate. Invalid or unknown-track events move atomically to `failed/`. After correcting the catalog or event, retry that directory explicitly:

```bash
bin/record-play-history.py --database /tmp/play-history.sqlite3 \
  --manifest /tmp/mdk-radio-manifest-v1.json \
  --spool-dir /tmp/play-history-spool --retry-failed
```

GREEN spools from the selected music source's track-start callback before
crossfade and before sonic watermarks are mixed. BLUE has no history callback
while retained as a rollback process, so it cannot add events for tracks that
are not being served publicly. If public traffic is deliberately rolled back
to BLUE, history will have a gap until GREEN resumes; enabling BLUE capture
would require an explicit change to this single-source policy.

## Report CLI

```bash
bin/generate-play-report.py \
  --database /tmp/play-history.sqlite3 \
  --template web/stats/index.template.html \
  --css web/stats/stats.css \
  --html-output /tmp/mdk-play-report/index.html \
  --json-output /tmp/mdk-play-report/stats.json
```

Both outputs use temporary files in their destination directories and `os.replace()`. The HTML is complete without JavaScript; its small inline script adds optional search and section filtering. No external libraries are loaded.

Album expected plays are proportional to the number of radio-ready catalog tracks. A nearby album repetition means that the album appeared among the preceding 3, 5, or 10 play positions. Current drought is measured from the last recorded play to report generation time.

Statistics begin with the first committed event. They are not retrospective, and missing callbacks can create gaps.

## Operational diagnostic use

Play history can distinguish a complete on-disk playlist from stale runtime
selection. During the 2026-09-02 v3.6 incident, comparison of the recent
event population with the catalog showed exactly 50 repeatedly played tracks;
that set exactly matched the 50-entry local emergency playlist. This was
evidence that Liquidsoap remained on the emergency source set even though the
on-disk active playlist contained the complete remote catalog. Use this as a
runtime diagnostic alongside playlist-file and Liquidsoap-log checks, not as a
replacement for them.

## Deployment and rollback

The versioned GREEN configuration integrates this callback with the existing
spool and consumer. Deploying a changed Liquidsoap configuration remains a
separate operational action. Validate with a temporary database and spool,
check the Liquidsoap configuration, and confirm permissions for runtime and
public output directories before deployment.

If report generation is rolled back, disable its report timer and preserve the
SQLite database and spool for diagnosis; do not delete or overwrite them. If
GREEN's history callback is rolled back, new history events stop until it is
restored. Do not restore the BLUE callback while BLUE is only a rollback
process. Removing the generated `/stats/` directory has no effect on the live
stream or existing now-playing frontend.
