# Catalog deployment runbook

The only catalog input consumed by this repository is the schema 1.0
`radio-manifest.json` exported by `mdk-catalog-tools`. `releases.csv` and
`tracks.csv` are not read or installed by the radio.

The deploy helper validates the input, generates the canonical remote M3U and
metadata maps in a staging directory, snapshots the catalog runtime files, and
publishes each file with an atomic rename. The canonical remote playlist is
published last. If an install or smoke check fails, the helper restores the
snapshot automatically.

It requires a coherent schema 1.0 manifest: declared release and track counts
must match the arrays; release and track IDs must be unique; releases must be
sequential; every track must belong to its declared release; each release's
track IDs and count must match its tracks; and every radio-ready track must
have a usable public HTTP(S) stream URL. The known `MDK150` publication remains
a regression sentinel (including its ten matching tracks and Internet Archive
identifier), but catalog size is not fixed.

## Pre-deploy tests

```sh
cd /opt/swr-radio
python3 -m unittest discover -s tests -p 'test_*.py'
```

## Deploy (do not run until authorized)

Place the received export at `/tmp/radio-manifest.json`, then run:

```sh
cd /opt/swr-radio
./bin/deploy-catalog.py deploy --manifest /tmp/radio-manifest.json
```

The successful command prints the timestamped backup directory. It updates the
canonical remote playlist, but does not by itself prove that Liquidsoap has
activated it. The actual Liquidsoap input is
`/opt/swr-radio/cache/active-playlist.m3u`, configured with
`reload_mode="watch"`.

## Playlist roles and required runtime smoke check

- `/opt/swr-radio/cache/playlist.m3u` is the canonical remote playlist
  generated from the catalog.
- `/opt/swr-radio/cache/active-playlist.m3u` is the runtime-selected playlist
  consumed by Liquidsoap.
- `/opt/swr-radio/cache/emergency-local-enriched.m3u` is the local failover
  playlist.

After every catalog deployment, confirm the intended failover mode. When the
intended mode is `remote`, verify that `active-playlist.m3u` has been
synchronized from the newly generated remote playlist and then verify runtime
behavior, not merely file contents. Check that Liquidsoap has moved off any
previous local/emergency source set (for example, by confirming its prepared
content is no longer under `/opt/swr-radio/emergency/tracks/`). A successful
catalog deployment and matching files on disk are insufficient evidence of
runtime activation.

In the 2026-09-02 incident, `reload_mode="watch"` did not reliably refresh
runtime behavior after failover atomically replaced `active-playlist.m3u`.
The controlled `swr-radio.service` restart implementation was tested in
production and rejected: it interrupted the live Icecast source mount, causing
external radio platforms to report the station offline. Two successful restart
attempts occurred at approximately `17:06:03Z` and `17:06:04Z`.

Automatic failover remains disabled pending the zero-downtime Liquidsoap
replacement. Do not treat watch mode, a replacement of `active-playlist.m3u`,
or a service restart as the normal failover design. The temporary sudoers rule
for the rejected restart approach is cleanup pending after the replacement has
been validated; do not use or remove it as part of routine catalog work.

### Known-good incident recovery

The recovery used for the 2026-09-02 stale emergency-playlist incident was:

1. Use the official failover activation mechanism to call
   `module.activate(module.REMOTE_PLAYLIST, "remote")`.
2. Restart only `swr-radio.service`.
3. Verify from runtime output that Liquidsoap has left the emergency-local set.

This is historical emergency recovery only. It is not an acceptable automatic
failover action because restarting Liquidsoap interrupts the live mount. The
replacement must switch persistent sources inside the running Liquidsoap
process while the single `output.icecast` remains alive.

### Proposed zero-downtime design (not deployed)

Define persistent remote and local `playlist` source objects in Liquidsoap and
place a track-sensitive `switch` before the existing crossfade and single
`output.icecast`. Enable only Liquidsoap's local Unix control socket with mode
`0600`, then register fixed local/remote commands using `server.register`.
Each command should set a process-local mode, explicitly call the selected
playlist's `reload(empty_queue=true)` when required, and return an
acknowledgement. `archive-failover.py` should request that command over the
local socket and require its acknowledgement; it must not restart, signal, or
replace the Liquidsoap process.

This design keeps both source objects and the Icecast output alive. With a
track-sensitive switch, selection changes at a track boundary rather than
tearing down the mount. It requires an isolated end-to-end test and a reviewed
one-time Liquidsoap configuration deployment before the disabled timer can be
enabled.

## Full radio release ordering

For a release that changes static visual assets and/or the frontend, publish in
this order: static assets first, catalog second, frontend last. The catalog
step above regenerates and atomically installs the runtime manifest, playlist,
now-playing metadata map, and release metadata map; it does not publish
waveforms, cover previews, or frontend files. Verify those public assets before
deploying the catalog, then cache-bust and publish the frontend only after the
new catalog and maps have passed their smoke check.

## Rollback

To restore the most recently created catalog backup:

```sh
cd /opt/swr-radio
./bin/deploy-catalog.py rollback --backup latest
```

For an unambiguous historical rollback, pass the timestamped directory printed
by deploy instead of `latest`.
