# GREEN Liquidsoap stack

`liquidsoap/swr-radio-green.liq` contains the version-controlled production
logic for the public Liquidsoap process. It reads the remote catalog and
enriched local emergency playlists directly, owns the public output at
`/green-test.mp3`, and does not read `active-playlist.m3u`. Its log, Unix
socket, and systemd runtime directory remain separate from BLUE.

## Runtime state and control

`liquidsoap/failover-control.liq` owns the desired/runtime state. A command
increments `transition_id`, records `requested_at`, reloads the chosen
playlist, and then records `command_ack_at`. The acknowledgment reports the
old `runtime_mode` and `runtime_verified=false` until the selected playlist's
`source.on_track` callback confirms a real track. That callback records the
actual origin, track and release IDs, and observation time. Status therefore
represents both an outstanding request and what is actually being played.

The intended commands are:

- `failover.status`
- `failover.remote`
- `failover.local`

Remote and local transitions both call the Liquidsoap 2.2.4 playlist
`reload(empty_queue=true)` method. This discards queued requests from the
previous playlist contents; remote randomization and local normal ordering are
then applied by their persistent playlist sources. The selector itself is
track-sensitive and does not use filesystem watch events.

Liquidsoap 2.2.4's standard `playlist` operator registers per-source `skip`,
`next`, `reload`, and `uri` commands. The control module re-registers those
same names after all playlist sources are constructed; the replacement handlers
reject the command and direct callers to the three `failover.*` commands. This
blocks queue inspection, direct skipping/reloading, and changing a playlist URI.
The GREEN server has no TCP/telnet listener, and its Unix socket is mode `0600`
inside `/run/swr-radio-green/`; only the socket owner (`diego`) and root can
access it. No arbitrary evaluation command is registered.

An isolated 2.2.4 `help` inventory also showed process commands `exit`, `quit`,
`help`, `uptime`, and `version`; read-only request commands `request.alive`,
`request.all`, `request.metadata`, `request.on_air`, `request.resolving`, and
`request.trace`; and `var.get`, `var.list`, and `var.set`. GREEN replaces
`exit`, `quit`, and `var.set` with rejecting handlers after output construction.
The other process, request, and variable commands are read-only. Playlist
command names remain visible in `help`, but calls are rejected. No `push`,
`queue`, or `flush` command is registered because GREEN has no request-queue
source. `dummy.*` commands in the fixture are created only by its dummy sink;
the production Icecast output does not expose that namespace. The isolated
test compares the complete observed command list with an explicit inventory
and fails if it changes. The socket's `0600` permission is the access boundary
for the remaining read-only commands.

## Public source and telemetry

The selected GREEN source's `on_track` callback updates in-process status and
records the track start through `play-history.liq`. Both remote and local
playlists use this callback, so only a source that reaches the selected
track-sensitive switch contributes a play event. BLUE deliberately has no
play-history callback while retained for rollback.

Now-playing and listener analytics use `/green-test.mp3`, the public mount.
The archive failover timer remains disabled; GREEN has no automatic failover
supervisor in this phase. GREEN playlists use `reload_mode="never"`; catalog
refresh behavior remains separate and is not provided by the current deploy
helper.

The audio format, bitrate, output metadata, crossfade, station-mark gain, mix,
and safe-output chain match the current BLUE config. Station marks are read
from the existing timed playlist without filesystem watch reloads.

## Private source credential and service

The unit expects `/etc/swr-radio/green.env`, outside the repository, to be
owned by `root:diego`, mode `0640`, and to contain `ICECAST_SOURCE_PASSWORD`.
The Liquidsoap config obtains that variable with `environment.get`; no source
credential is tracked. The service is a separate foreground Liquidsoap
process, runs as `diego`, uses a dedicated runtime directory, and does not
control BLUE or Icecast.

Before deployment, confirm the private environment file, public mount
availability, Icecast source authentication, source capacity, playlist
readiness, and the actual socket command surface on the target host. Do not
enable the archive failover timer as part of this phase.

## Read-only runtime checklist

Run these checks as `diego` (the environment file is group-readable). They
make no Icecast admin calls and do not remove a stale socket:

```sh
curl --fail --silent --show-error http://127.0.0.1:8000/status-json.xsl > /tmp/green-icecast-status.json
jq -e '([.icestats.source] | flatten | any(.listenurl | endswith("/green-test.mp3")))' /tmp/green-icecast-status.json
test -r /opt/swr-radio/cache/playlist.m3u
test -r /opt/swr-radio/cache/emergency-local-enriched.m3u
test -r /opt/swr-radio/cache/audio-marks-timed.m3u
test -r /etc/swr-radio/green.env
test "$(stat -c '%U:%G:%a' /etc/swr-radio/green.env)" = 'root:diego:640'
test -w /opt/swr-radio/logs
test ! -e /run/swr-radio-green/control.sock && test ! -L /run/swr-radio-green/control.sock
```

If the socket path exists, inspect it without deleting it: a connectable socket
means GREEN is running; a non-connectable stale socket needs explicit review.
These Icecast checks only GET source status. Never print or `cat` the
environment file.

The unit has no `Requires=`, `PartOf=`, or stop/restart action for BLUE or
Icecast. `After=icecast2.service` only orders startup; it does not control that
service. `RestartSec=10` and a three-start limit per five minutes bound
connection/authentication failure retries. systemd removes the dedicated
`RuntimeDirectory` on stop, including the socket. `PrivateTmp=true` only
isolates `/tmp`; GREEN's socket, logs, and playlists are under `/run` and
`/opt`, so the namespace does not hide required files.
