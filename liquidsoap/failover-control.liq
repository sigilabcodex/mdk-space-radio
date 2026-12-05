# Shared, version-controlled control logic for the isolated GREEN process.
# The caller must define remote_playlist and local_playlist before including.

green_desired_mode = ref("remote")
green_runtime_mode = ref("unknown")
green_transition_id = ref(0)
green_requested_at = ref("unknown")
green_command_ack_at = ref("unknown")
green_first_observed_track_at = ref("unknown")
green_current_track_id = ref("")
green_current_release_id = ref("")
green_current_source_origin = ref("unknown")
green_runtime_verified = ref(false)

def green_clean(value) =
  # Metadata is emitted as a compact key/value response. Strip delimiters and
  # line breaks so catalog strings cannot add fields to the control response.
  string.replace(pattern="[;\\n\\r]", fun (_) -> "_", value)
end

def green_on_track(origin, metadata) =
  track_id = list.assoc(default="", "track_id", metadata)
  release_id = list.assoc(default="", "release_id", metadata)
  observed_at = "#{time()}"
  green_runtime_mode := origin
  if green_desired_mode() == origin then
    green_first_observed_track_at := observed_at
  end
  green_current_track_id := track_id
  green_current_release_id := release_id
  green_current_source_origin := origin
  green_runtime_verified := green_desired_mode() == origin
end

def green_status(argument) =
  if argument != "" then
    "error status accepts no arguments"
  else
    "desired_mode=#{green_desired_mode()};runtime_mode=#{green_runtime_mode()};transition_id=#{green_transition_id()};requested_at=#{green_requested_at()};command_ack_at=#{green_command_ack_at()};first_observed_track_at=#{green_first_observed_track_at()};current_track_id=#{green_clean(green_current_track_id())};current_release_id=#{green_clean(green_current_release_id())};current_source_origin=#{green_current_source_origin()};runtime_verified=#{green_runtime_verified()}"
  end
end

def green_reject_playlist_command(_argument) =
  if _argument == "" then
    "error use failover.remote, failover.local, or failover.status"
  else
    "error use failover.remote, failover.local, or failover.status"
  end
end

def green_request_mode(mode, argument) =
  if argument != "" then
    "error mode commands accept no arguments"
  else
    if mode == "remote" then
      green_desired_mode := "remote"
      ref.incr(green_transition_id)
      green_requested_at := "#{time()}"
      green_first_observed_track_at := "unknown"
      green_runtime_verified := false
      # Replacing the queue drops requests left from an earlier selection.
      remote_playlist.reload(empty_queue=true)
      green_command_ack_at := "#{time()}"
      "ok transition_id=#{green_transition_id()} desired_mode=remote runtime_mode=#{green_runtime_mode()} runtime_verified=#{green_runtime_verified()}"
    else
      if mode == "local" then
        green_desired_mode := "local"
        ref.incr(green_transition_id)
        green_requested_at := "#{time()}"
        green_first_observed_track_at := "unknown"
        green_runtime_verified := false
        # Local playlist mode is normal (stable file ordering), and this refresh
        # starts it with the exact current local emergency list.
        local_playlist.reload(empty_queue=true)
        green_command_ack_at := "#{time()}"
        "ok transition_id=#{green_transition_id()} desired_mode=local runtime_mode=#{green_runtime_mode()} runtime_verified=#{green_runtime_verified()}"
      else
        "error unsupported mode"
      end
    end
  end
end

server.register(
  namespace="failover",
  description="Read GREEN source state",
  "status",
  green_status
)

# Liquidsoap 2.2.4's playlist() helper registers these four commands on every
# playlist ID. Re-register them after playlist construction to replace their
# skip/reload/URI mutation behavior and their queued-URI listing.
green_playlist_ids = [
  "green-remote-playlist",
  "green-local-emergency-playlist",
  "green-station-marks",
]
green_playlist_commands = ["skip", "next", "reload", "uri"]
list.iter(
  fun (source_id) -> list.iter(
    fun (command) -> server.register(
      namespace=source_id,
      description="Disabled; use the failover control API",
      command,
      green_reject_playlist_command
    ),
    green_playlist_commands
  ),
  green_playlist_ids
)

server.register(
  namespace="failover",
  description="Select GREEN remote playlist at the next track boundary",
  "remote",
  fun (argument) -> green_request_mode("remote", argument)
)

server.register(
  namespace="failover",
  description="Select GREEN local emergency playlist at the next track boundary",
  "local",
  fun (argument) -> green_request_mode("local", argument)
)

# Call after output construction because output operators can register their
# own commands while being built.
def green_lock_global_commands() =
  server.register(
    namespace="",
    description="Disabled; GREEN lifecycle is managed by systemd",
    "exit",
    fun (_) -> "error command disabled"
  )
  server.register(
    namespace="",
    description="Disabled; GREEN lifecycle is managed by systemd",
    "quit",
    fun (_) -> "error command disabled"
  )
  server.register(
    namespace="var",
    description="Disabled; GREEN runtime variables are not remotely writable",
    "set",
    fun (_) -> "error command disabled"
  )
end
