# Production reconciliation — 2026-12-05

## Evidence captured

- Host: `MDK`; local clock: `2026-12-05 13:26 EST`.
- Git checkout: branch `codex/atlas-alpha1-prep-20261120`, HEAD `cc560debfa681396c82cef81d371c2fc7e92f1b1`; remote `origin` is `git@github.com:sigilabcodex/mdk-space-radio.git`.
- `origin/main` is `9486f0da9fe8faded7c30f1d4b41a69ab465f7e5`; merge base is `4d82446c3004c300e9ff05aefe0248e97aecd12e`. The current branch has 22 commits beyond that base; `origin/main` has one distinct commit beyond it. This is divergent history, not a safe fast-forward publication.
- Worktree was already dirty across 183 paths (tracked modifications and untracked files). It includes production code and operational records as well as experiments, generated packages, backups, and runtime files. No changes were staged or committed during this reconciliation.
- GREEN (`PID 1244238`, `/opt/swr-radio/liquidsoap/swr-radio-green.liq`), BLUE (`PID 1765`), and Icecast were active. Icecast exposed `/green-test.mp3` with five listeners.
- Read-only GREEN control status returned `desired_mode=remote`, `runtime_mode=remote`, `runtime_verified=true`, current track `MDK040-D01-T01` / release `MDK040`.
- GREEN's configured source is `/opt/swr-radio/cache/playlist.m3u`, with `reload_mode="never"`; its track-sensitive selector and `failover.remote` command are in the live configuration. The command calls `remote_playlist.reload(empty_queue=true)`. GREEN does not read `active-playlist.m3u`; that older file is BLUE's separate input.
- Catalog files and generated playlist on disk were from Nov 15: `catalog/radio-manifest.json` and `data/radio-manifest.json` agree at 166 releases / 1,239 tracks. The manifest has no explicit revision field; its `generated_at` value is `2026-10-12T13:00:00+00:00`. `cache/playlist.m3u` has 1,239 entries. `cache/active-playlist.m3u` has 1,217 entries and was last changed Oct 12. The 1,217 count is not the active GREEN playlist. GREEN started Nov 18 with `reload_mode="never"`; current runtime status proves remote playback but does not expose the full loaded queue. The on-disk GREEN source has 1,239 entries and the active track resolves to that catalog.
- The catalog deployment helper snapshots catalog/data manifest, playlist and metadata maps, then atomically installs them. It does not install waveform or cover assets, and its deployment smoke check proves disk state plus an Icecast source, not that GREEN loaded a new playlist.
- Web deployment parity remains unverified. The inspected nginx configuration did not identify a Radio document root, local/public HTTP asset checks were unavailable, and no runtime evidence tied the modified `web/` sources to served files. The snapshot therefore captures the verified Radio backend and operations; it does not claim to be a complete web frontend production snapshot. Resolve the Hestia/vhost document root and compare served file hashes in a separate read-only pass before including frontend changes.

## MDK170 candidate

- Handoff: `/tmp/radio-catalog-sync-170.zip`; extracted Radio package: `/tmp/radio-catalog-sync-170-staging/`.
- All handoff SHA-256 entries verified from the staging directory. Production `deploy-catalog.py` manifest validation passes.
- Compared with the installed 166-release manifest: 4 releases / 30 tracks are added (MDK167–MDK170); no old release or track IDs are removed. Twenty-two existing track records for MDK164–166 only add waveform-sidecar references.
- Candidate has 170 releases / 1,269 radio-ready tracks. The production generator produced a 1,269-entry playlist and both metadata maps under `/tmp/radio-catalog-sync-170-candidate-20261205/install/`.
- Candidate manifest SHA-256: `1246a5d4e0b6708869a5dcddc32ebd4028abaac408a6731fd36ebfa02a2a5769`.
- Thirty handoff waveforms (MDK167–170) pass `publish-waveform-sidecars.py` schema validation; MDK169 and MDK170 cover previews are staged. The handoff audio inventory includes all 14 radio stream URLs for MDK169–170.
- **Not fully activation-ready:** public HTTP checks were unavailable from this session. The handoff contains no sidecars for the 23 newly referenced MDK164–166 tracks, and their public availability could not be confirmed. Archive media availability also could not be checked because network DNS was unavailable. Resolve these asset checks before activation.
- A file-for-file rollback copy of the five catalog deploy inputs, plus BLUE's distinct active playlist as evidence, is at `/tmp/radio-catalog-sync-170-candidate-20261205/rollback/`. No live catalog, web asset, playlist, or service was changed.

## Git snapshot and publication plan

The current branch includes desktop Atlas work and diverges from `origin/main`; publishing it as the production baseline would mix independent work. Do not push this branch, merge either history automatically, force-push, or reset it.

An isolated snapshot was prepared from the locally recorded `origin/main` base, without switching or cleaning the original worktree. Branch `production/reconciliation-20261205` contains reviewed commit `6eef372` (`Snapshot reconciled production radio implementation`), parented on `9486f0d`. Its 27-file scope is the Radio manifest; catalog, M3U, now-playing, play-history, analytics and asset utilities; GREEN Liquidsoap/control and service; and catalog/Green/infra/play-history/analytics operating docs. `.env` files, private data, `cache/`, `data/`, `logs/`, `snapshots/`, backups, artifacts, staging/preview/experimental trees, audio, generated website packages, session transcripts, and unrelated dirty paths were excluded. The staged path list passed `git diff --cached --check`; a credential-pattern scan found no matching values. No tests were run.

Publication procedure, after creating and reviewing that isolated commit:

```sh
git fetch origin
# Confirm the new remote branch name is available and review the one-commit snapshot.
git -C /tmp/swr-radio-production log --oneline --decorate -2
git -C /tmp/swr-radio-production show --stat --oneline 6eef372
git -C /tmp/swr-radio-production push -u origin production/reconciliation-20261205
```

This procedure was not run. Push the new branch only, without force. Do not push to `main`. If the remote branch name already exists or the reviewed commit identity changes, stop and reconcile first. The desktop reconciliation should fetch this branch, compare the branch's source files against each side independently, and resolve file-level conflicts explicitly; preserve both histories and do not replace either working tree wholesale.

## Activation procedure (not executed)

After resolving missing/availability checks and receiving explicit live-activation approval:

1. Reconfirm the GREEN status socket still reports remote and runtime-verified, the current mount, current track, and listeners. Save the candidate's separate rollback snapshot.
2. Install waveform sidecars and cover previews through their existing static asset deployment mechanism, then GET-check every new asset from the public origin. Check all MDK164–170 references affected by this handoff.
3. Run `./bin/deploy-catalog.py deploy --manifest /tmp/radio-catalog-sync-170-staging/radio-manifest.json`. This updates catalog/data manifest, canonical playlist and metadata maps; it does not restart a service.
4. Confirm those files and the 1,269 playlist entries. Then issue `failover.remote` on `/run/swr-radio-green/control.sock`; this is the verified in-process reload command, not a service restart. Confirm the same Icecast mount remains available, GREEN status becomes runtime-verified on remote, and subsequent track IDs include MDK167–170.
5. If validation fails, restore the timestamped backup printed by the helper using `./bin/deploy-catalog.py rollback --backup <timestamped-directory>`, then issue `failover.remote` to reload the restored remote playlist and verify runtime status. Do not restart Liquidsoap.

## Versioned catalog consumer requirements

Keep the Radio consumer independent from the catalog publisher and existing streaming services. It should fetch an explicitly selected immutable revision (never implicit `latest`), verify the signed/declared manifest digest and every artifact checksum, validate Radio schema/track identities/stream URLs/sidecar references, stage all files away from live paths, and record a separate last-known-good revision. Promotion should snapshot the current catalog and assets, atomically publish assets and catalog outputs, then use only the GREEN control socket's acknowledged remote reload. Persist desired, staged, active, and last-known-good revisions plus validation errors in a status file/CLI. Rollback should restore files and request the same acknowledged reload. A deployment smoke test must confirm the expected revision through GREEN track/status evidence, not merely compare files. No consumer should restart or reconfigure Liquidsoap, Icecast, nginx, or failover services.
