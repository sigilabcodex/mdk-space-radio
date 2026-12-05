# Canonical Liquidsoap broadcast logic for the public GREEN source.
# Do not point this process at BLUE's mount or mutable active-playlist file.

settings.log.file.path := "/opt/swr-radio/logs/liquidsoap-green.log"
settings.log.stdout := true
settings.server.socket := true
settings.server.socket.path := "/run/swr-radio-green/control.sock"
settings.server.socket.permissions := 0o600
settings.server.telnet := false

green_icecast_password = environment.get(default="", "ICECAST_SOURCE_PASSWORD")

remote_playlist = playlist(
  id="green-remote-playlist",
  mode="randomize",
  reload_mode="never",
  "/opt/swr-radio/cache/playlist.m3u"
)

local_playlist = playlist(
  id="green-local-emergency-playlist",
  mode="normal",
  reload_mode="never",
  "/opt/swr-radio/cache/emergency-local-enriched.m3u"
)

green_marks = playlist(
  id="green-station-marks",
  mode="normal",
  reload_mode="never",
  "/opt/swr-radio/cache/audio-marks-timed.m3u"
)

%include "play-history.liq"
%include "failover-control.liq"

# These observers run on the selected playlist's actual track marks, rather
# than when a command changes desired mode. Now-playing and analytics remain
# separate processes that observe GREEN's public Icecast mount.
remote_observed_source = source.on_track(
  id="green-remote-observer",
  remote_playlist,
  fun (metadata) -> begin
    green_on_track("remote", metadata)
    record_play_start(metadata)
  end
)

local_observed_source = source.on_track(
  id="green-local-observer",
  local_playlist,
  fun (metadata) -> begin
    green_on_track("local", metadata)
    record_play_start(metadata)
  end
)

remote_switch_source = mksafe(remote_observed_source)
local_switch_source = mksafe(local_observed_source)

green_music = switch(track_sensitive=true, [
  ({ green_desired_mode() == "local" }, local_switch_source),
  ({ true }, remote_switch_source),
])

# Match BLUE: ten-second crossfade, the independently timed timed station IDs
# at the deployed 2.00 gain, mixed without normalization, then made safe.
green_music = crossfade(duration=10., green_music)

green_marks = amplify(2.00, green_marks)
green_radio = add(normalize=false, [green_music, green_marks])
green_radio = mksafe(green_radio)

output.icecast(
  %mp3(bitrate=160),
  host="127.0.0.1",
  port=8000,
  password=green_icecast_password,
  mount="green-test.mp3",
  name="MDK Space Radio",
  description="MDK experimental electronic music from the Internet Archive",
  genre="Experimental Electronic",
  url="https://mdkband.com",
  green_radio
)

# Output construction can register server commands; lock process-global
# mutations last so those commands cannot supersede the GREEN policy.
green_lock_global_commands()
