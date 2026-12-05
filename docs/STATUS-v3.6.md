# MDK Space Radio v3.6 production milestone

Deployed and smoke-tested on 2026-09-02.

## Canonical production state

- Catalog: 157 releases, 1,166 tracks, and 1,166 `radio_ready` tracks.
- Active manifest: `/opt/swr-radio/data/radio-manifest.json`.
- Runtime outputs: `/opt/swr-radio/cache/playlist.m3u`,
  `/opt/swr-radio/cache/playlist-nowplaying-map.json`, and
  `/opt/swr-radio/cache/release-metadata-map.json`.
- Public waveform sidecars: 1,166 JSON files in
  `/home/mdk/web/radio.mdkband.com/public_html/waveforms/`.
- Public cover previews: 157 files in
  `/home/mdk/web/radio.mdkband.com/public_html/covers/preview/`.

The frontend reads `now-playing.json`; `update-now-playing.py` resolves the
current track against `playlist-nowplaying-map.json`, which is generated from
the active manifest by `generate-m3u.py`. Release-level metadata is available
through `release-metadata-map.json`. The catalog carries the public static
asset contracts: each release can provide `cover_url` and `cover_thumb_url`,
and each track can provide `waveform_sidecar_url`. The generated now-playing
map propagates `cover_url`, `cover_thumb_url`, `waveform_sidecar_url`,
`track_id`, and `release_id`; the updater consequently exposes the thumbnail
and waveform URL in `now-playing.json` for a matched track.

`cover_thumb_url` is the public preview URL (for example,
`https://radio.mdkband.com/covers/preview/MDK001.webp`).
`waveform_sidecar_url` is a canonical same-origin path of the form
`/waveforms/MDKnnn-Dnn-Tnn.json` and must match its `track_id`.

## Deployment order and cache busting

Use this order for v3.6-style releases:

1. Publish and verify static assets first: waveform sidecars, then cover
   previews.
2. Deploy the catalog with `bin/deploy-catalog.py`; this regenerates the
   playlist and both metadata maps from the manifest.
3. Publish frontend files last.

The v3.6 frontend publication was `index.html`, `styles.css`, and `app.js`.
Use a single UTC deployment timestamp as the cache-busting version in the
frontend asset references, replacing the deployment placeholder before
publication. The deployed v3.6 version was `20260902T154412Z`. Verify the
public CSS and JavaScript URLs after publication rather than relying on a
browser cache.

## Snapshots and rollback

- Catalog rollback snapshot:
  `/opt/swr-radio/snapshots/catalog-deploy/20260902T152241Z`.
- Static-asset snapshot:
  `/opt/swr-radio/snapshots/static-assets/20260902T053551Z`.
- Frontend rollback backup:
  `/opt/swr-radio/snapshots/frontend-v36/20260902T154412Z`.

For catalog rollback, use:

```sh
cd /opt/swr-radio
./bin/deploy-catalog.py rollback --backup /opt/swr-radio/snapshots/catalog-deploy/20260902T152241Z
```

Restore static assets or frontend files from their corresponding snapshot only
when that component must be rolled back. Keep the three deployment layers
consistent: if an asset rollback changes catalog-referenced URLs, roll back the
catalog before publishing a frontend that relies on them.

## Permissions and publication

`public_html` is owned by `mdk:www-data`. Although `diego` has an ACL entry,
its effective ACL mask is `r-x`, so it cannot create atomic `.next` files in
that directory. Publish the final frontend files with privileged
`install`/`mv`, preserving owner `mdk`, group `www-data`, and mode `0644`.

`covers/preview` was deliberately created as `diego:www-data` with mode
`0755`; the waveform directory is `diego:www-data`. Do not assume the frontend
publication permissions apply to those asset directories.

## Smoke checks completed

- `deploy-catalog.py deploy` completed; its pre-deployment Python suite had
  99 passing tests.
- Representative public waveform and preview URLs returned HTTP 200 with the
  correct MIME types.
- The playlist and maps were regenerated from the active 157/1,166 manifest.
- `now-playing.json` exposed both `cover_thumb_url` and
  `waveform_sidecar_url` after the metadata propagation fix.
- The public v3.6 index, CSS, and JavaScript returned HTTP 200 with correct
  MIME types. Settings, reduce-interface-motion, cover/waveform transitions,
  Spectrum Monitor, Transmission Log, TXT Relay, and `/stats` were verified;
  the `INCOMING SIGNAL` transition state was observed.

No Liquidsoap, Icecast, nginx, or other service restart was required for the
catalog, static-asset, or frontend deployment itself. The post-deployment
playlist incident below was a separate runtime recovery that did require a
Liquidsoap restart. Icecast remained active throughout.

## Post-deployment playlist incident

### Impact and confirmed scope

Immediately after the v3.6 deployment, the station appeared to repeat a
limited selection. This was not a catalog, frontend, or now-playing failure.
Both on-disk catalog playlists were complete: `cache/playlist.m3u` and
`cache/active-playlist.m3u` each contained 1,166 entries and 1,166 unique
`track_id` values, with no IDs unique to either file and an intersection of
1,166. They were different random permutations (zero matching positions; not
the same order).

Play history at `/opt/swr-radio/data/play-history.sqlite3` proved the runtime
impact. Of 10,902 events, 1,118 tracks and 151 releases had ever played; 48
tracks and 6 releases had not. The last 24 hours had 219 plays but exactly 50
unique tracks across 41 releases; the last 48 hours had 436 plays and the same
50 tracks and 41 releases. In contrast, the last seven days contained 1,439
plays across 685 tracks and 149 releases. The distribution separated into most
catalog tracks at 0–8 plays and exactly 50 tracks at 115–121 plays.

Those 50 high-play tracks exactly matched the 50 entries in
`cache/emergency-local-enriched.m3u`: intersection 50, with no high-play track
outside the emergency set and no emergency track outside the high-play set.
Liquidsoap logs also continued to prepare files under
`/opt/swr-radio/emergency/tracks/` through the morning of 2026-09-02, including
`MDK105-D01-T03`, `MDK112-D01-T05`, and `MDK073-D01-T02`. The confirmed
failure was therefore stale in-memory Liquidsoap playlist state left on the
50-track emergency-local selection, despite the full remote catalog being in
the active playlist file.

This rules out an incomplete `playlist.m3u`, an incomplete
`active-playlist.m3u`, missing MDK150–157 entries, the frontend, and
now-playing metadata as the incident cause.

### Runtime boundary and recovery

The Liquidsoap configuration uses
`/opt/swr-radio/cache/active-playlist.m3u` with `reload_mode="watch"`.
`archive-failover.py` activates a source by writing a temporary file in
`cache/`, fsyncing it, setting mode `0600`, and atomically replacing
`active-playlist.m3u` with `os.replace()` before fsyncing the directory.

Production evidence proves that `reload_mode="watch"` did not reliably refresh
the runtime playlist after this failover replacement. The interaction between
watch-based reload and atomic replacement is suspected, but this incident does
not prove a deeper Liquidsoap implementation cause.

Recovery at `2026-09-02T16:22:35Z` used the official failover activation call:

```python
module.activate(module.REMOTE_PLAYLIST, "remote")
```

It logged `SWITCH mode=remote source=/opt/swr-radio/cache/playlist.m3u
active=/opt/swr-radio/cache/active-playlist.m3u`. The recovery then restarted
only `swr-radio.service` (Liquidsoap): PID 1896 was replaced by PID 1857707.
Icecast, nginx, catalog files, static assets, and frontend files were not
restarted or redeployed. Immediately afterwards, logs stopped preparing
`emergency/tracks` files and prepared remote content through a temporary
processed file such as `/tmp/liq-processfdc051.mp3`, restoring the full
1,166-track remote catalog.

### Rejected restart mechanism and pending replacement

The controlled-restart implementation was tested after deployment and rejected.
Restarting `swr-radio.service` interrupted the live Icecast source mount and
caused external radio platforms to report the station offline. Two successful
`RUNTIME-REFRESH` restarts occurred approximately one second apart at
`17:06:03Z` and `17:06:04Z`. Automatic failover is disabled pending a
zero-downtime replacement.

The 2026-09-02 manual restart remains historical emergency recovery only; it
is not the normal failover design. The installed sudoers rule for the rejected
approach is now unnecessary but must remain untouched until the replacement is
validated, then be removed in a separately authorized cleanup.

The proposed replacement uses two persistent Liquidsoap playlist sources,
selected inside the running process by a track-sensitive `switch` controlled
through a local Unix socket with mode `0600` and `server.register` commands. The
single `output.icecast` remains alive while the selected source changes. The
commands will explicitly reload the selected playlist when needed and return an
acknowledgement to the failover controller. No service restart, Icecast action,
or process replacement is permitted for a local/remote transition.

Liquidsoap `reload_mode="watch"` plus atomic replacement is an observed
operational failure: the file changed but the running station stayed on the
emergency set. The deeper implementation cause is not proven. The proposed
explicit in-process command avoids relying on that observed watch behavior and
requires isolated end-to-end validation before deployment.
